# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import logging
import hmac
import hashlib
import base64
import re
import pprint

from werkzeug.exceptions import Forbidden
from markupsafe import Markup
from odoo import http, _
from odoo.http import request
from odoo.addons.payment.logging import get_payment_logger

try:
    from odoo.addons.account_payment.controllers.portal import PaymentPortal
except ImportError:
    PaymentPortal = object

_logger = get_payment_logger(__name__)

class DivitController(http.Controller):
    _webhook_url = '/payment/divit/webhook'

    @http.route(_webhook_url, type='http', auth='public', methods=['GET', 'POST'], csrf=False, save_session=False)
    def divit_webhook(self, **kwargs):
        """ Processes Divit webhook notifications and user returns. """
        
        if request.httprequest.method == 'GET':
            _logger.info("--- [RETURN] USER RETURNED TO WEBHOOK URL VIA GET ---")
            return request.redirect('/payment/status')

        # Limit webhook payload size to prevent Denial of Service (max 100KB)
        content_length = request.httprequest.content_length
        if content_length and content_length > 102400:
            _logger.warning("[WEBHOOK] Rejected payload: Content-Length (%s bytes) exceeds limit (100KB)", content_length)
            return request.make_response("Payload Too Large", status=413)

        try:
            raw_body = request.httprequest.data
            _logger.info("--- [WEBHOOK] POST ATTEMPT RECEIVED ---")

            signature_header = request.httprequest.headers.get('X-DIVIT-SIGNATURE')

            if not signature_header:
                _logger.warning("[WEBHOOK] Missing signature header.")
                raise Forbidden()

            # --- DEVELOPER BYPASS FOR TESTING WITH CURL ---
            is_valid_signature = False

            t_match = re.search(r't=(\d+)', signature_header)
            s1_match = re.search(r's1=([^,]+)', signature_header)
            
            if not t_match or not s1_match:
                _logger.warning("[WEBHOOK] Malformed header: %s", signature_header)
                raise Forbidden()

            timestamp = t_match.group(1)
            received_sig = s1_match.group(1)

            provider_sudo = request.env['payment.provider'].sudo().search([('code', '=', 'divit')], limit=1)
            secret_key = provider_sudo.divit_test_webhook_secret_key if provider_sudo.state == 'test' else provider_sudo.divit_webhook_secret_key

            decoded_body = raw_body.decode('utf-8')
            signed_payload = f"{timestamp}.{decoded_body}"
            expected_sig = base64.b64encode(
                hmac.new(secret_key.encode('utf-8'), signed_payload.encode('utf-8'), hashlib.sha256).digest()
            ).decode('utf-8')
            
            if hmac.compare_digest(expected_sig, received_sig):
                is_valid_signature = True
            else:
                _logger.warning("[WEBHOOK] SIG MISMATCH! Expected: %s", expected_sig)

            if not is_valid_signature:
                raise Forbidden()

            data = json.loads(raw_body.decode('utf-8'))
            _logger.info("--- [WEBHOOK] Signature Verified. Parsed Dictionary:\n%s", pprint.pformat(data))
            
            # Extract Divit details
            event_data = data.get('eventData', {})
            event_id = data.get('event', {}).get('eventId')
            divit_order_id = event_data.get('orderID') or event_data.get('OrderID') or event_data.get('id') or 'Unknown_ID'
            
            if not divit_order_id:
                _logger.error("--- [WEBHOOK] MISSING orderID IN PAYLOAD ---")
                return request.make_response("Missing ID", status=400)

            # Look for the unique Divit UUID
            tx_sudo = request.env['payment.transaction'].sudo().search([
                ('provider_reference', '=', divit_order_id),
                ('provider_code', '=', 'divit')
            ], limit=1)

            if tx_sudo:
                _logger.info("--- [WEBHOOK] FOUND TRANSACTION VIA ID: %s ---", tx_sudo.reference)
                
                if event_id == 2001:
                    # 1. MARK THE TRANSACTION AS CONFIRMED
                    if tx_sudo.state != 'done':
                        tx_sudo._set_done()
                        _logger.info("--- [SUCCESS] TRANSACTION SET TO DONE (CONFIRMED) ---")
                    
                    # BUILD DYNAMIC ADMIN LINK
                    provider_state = tx_sudo.provider_id.state
                    base_admin_url = "https://admin.divit.com.hk" if provider_state == 'prod' else "https://sandbox-admin.divit.dev"
                    divit_link = f"{base_admin_url}/en/orders/pay-now/order-information/{divit_order_id}"

                    # 2. WRITE THE CHATTER NOTE ON THE INVOICE
                    try:
                        for invoice in tx_sudo.invoice_ids:
                            # 1. Message with URL Link
                            raw_msg = f"Divit Payment Successful.<br/>Order ID: <a href='{divit_link}' target='_blank'><b>{divit_order_id}</b></a>"
                            
                            # Wrap it in Markup to tell Odoo it is safe HTML!
                            safe_msg = Markup(raw_msg)
                            
                            # 2. Fetch OdooBot (System) partner ID so it doesn't say "Public user"
                            odoobot_id = request.env.ref('base.partner_root').id
                            
                            invoice.message_post(
                                body=safe_msg,
                                author_id=odoobot_id,
                                subtype_xmlid='mail.mt_note'
                            )
                            _logger.info("--- [WEBHOOK] ADDED INTERNAL NOTE TO INVOICE %s ---", invoice.name)
                    except Exception as e:
                        _logger.debug("Could not add note to invoice chatter: %s", str(e))

                    # 3. ENVIRONMENT-AWARE PAYMENT REGISTRATION
                    try:
                        # Create a database quicksave. If _post_process fails, it rolls back to here!
                        with request.env.cr.savepoint():
                            tx_sudo._post_process()
                    except Exception as e:
                        _logger.info("--- [PROCESSING] NATIVE METHOD FAILED & ROLLED BACK: %s ---", str(e))

                    # FALLBACK: Explicitly setting the Memo, Journal, and Payment Method
                    for invoice in tx_sudo.invoice_ids:
                        if invoice.state == 'posted' and invoice.payment_state not in ['paid', 'in_payment']:
                            _logger.info("--- [INVOICING APP FALLBACK] FORCING PAYMENT FOR INVOICE %s ---", invoice.name)
                            try:
                                # 1. Grab the journal from the UI
                                divit_journal = tx_sudo.provider_id.journal_id
                                
                                # ODOO UI QUIRK BYPASS: If Odoo reverted it to Bank, force it to DVT!
                                if not divit_journal or divit_journal.name == 'Bank':
                                    _logger.info("--- [DEBUG] Bypassing UI Quirk. Forcing DVT Journal. ---")
                                    divit_journal = request.env['account.journal'].sudo().search([('code', '=', 'DVT')], limit=1)

                                # 2. Look up the exact backend method line
                                fps_method_line = request.env['account.payment.method.line'].sudo().search([
                                    ('journal_id', '=', divit_journal.id),
                                    '|',
                                    ('payment_method_id.code', '=', 'divit_fps'),
                                    ('name', '=', 'FPS by Divit') 
                                ], limit=1)

                                # 3. Build the wizard values
                                wizard_vals = {
                                    'amount': tx_sudo.amount,
                                    'communication': f"{divit_order_id}", 
                                }
                                
                                # 4. Explicitly attach the Journal and Method
                                if divit_journal:
                                    wizard_vals['journal_id'] = divit_journal.id
                                    
                                if fps_method_line:
                                    wizard_vals['payment_method_line_id'] = fps_method_line.id
                                    _logger.info("--- [INFO] FPS PAYMENT METHOD & DVT JOURNAL ATTACHED ---")
                                else:
                                    _logger.warning("--- [WARNING] FPS METHOD LINE NOT FOUND IN %s! ---", divit_journal.name)

                                payment_wizard = request.env['account.payment.register'].with_context(
                                    active_model='account.move',
                                    active_ids=[invoice.id]
                                ).sudo().create(wizard_vals)
                                
                                payment_wizard._create_payments()
                                _logger.info("--- [SUCCESS] INVOICE %s OFFICIALLY MARKED AS PAID VIA WIZARD ---", invoice.name)
                            except Exception as e:
                                _logger.error("--- [ERROR] COULD NOT REGISTER PAYMENT VIA FALLBACK: %s ---", str(e))

                elif event_id in [4000, 4001]:
                    tx_sudo._set_canceled()
                    _logger.info("--- [CANCELED] TRANSACTION SET TO CANCELED ---")

                return request.make_response(json.dumps({'status': 'success'}), headers=[('Content-Type', 'application/json')])
            else:
                _logger.error("--- [WEBHOOK] TRANSACTION NOT FOUND IN DATABASE --- Searched for: %s", divit_order_id)
                return request.make_response("Transaction Not Found", status=404)

        except Exception as e:
            _logger.error("[WEBHOOK] Critical Error: %s", str(e))
            return request.make_response("Error", status=500)


class PaymentPortalDivit(PaymentPortal):
    @http.route('/invoice/transaction/<int:invoice_id>', type='jsonrpc', auth="public", website=True)
    def invoice_transaction(self, invoice_id, access_token=None, **kwargs):
        res = super().invoice_transaction(invoice_id, access_token=access_token, **kwargs)
        return res