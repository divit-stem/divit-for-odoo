# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import requests
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _get_clean_base_reference(self):
        """
        Safely extracts the original origin document number, bypassing
        any payment re-try transaction suffixes (-1, -2, etc.)
        """
        self.ensure_one() # Ensures 'self' is a single record execution context

        # Scenario A: Payment originates from an Invoice
        if self.invoice_ids:
            return self.invoice_ids[:1].name

        # Scenario B: Payment originates from a Website/eCommerce Sales Order
        elif self.sale_order_ids:
            return self.sale_order_ids[:1].name

        # Scenario C: Fallback if it's a generic token validation or explicit statement
        return self.reference
    
    def _get_specific_rendering_values(self, processing_values):
        """ 
        OUTBOUND: Gets the token and generates the redirect URL.
        """
        res = super()._get_specific_rendering_values(processing_values)
        if self.provider_code != 'divit':
            return res

        api_key = self.provider_id.divit_test_api_key if self.provider_id.state == 'test' else self.provider_id.divit_prod_api_key
        api_endpoint = "https://sandbox-api.divit.dev/directpay/o/order" if self.provider_id.state == 'test' else "https://api.divit.com.hk/directpay/o/order"

        # DYNAMIC WEBHOOK URL: Pulls from Settings -> System Parameters -> web.base.url
        base_url = self.get_base_url() 
        webhook_url = f"{base_url.rstrip('/')}/payment/divit/webhook"

        # --- EXTRACT TRUE CUSTOMER DETAILS ---
        # Look at the invoice/order first to get the real customer, fallback to transaction partner
        true_customer = self.partner_id
        if self.invoice_ids:
            true_customer = self.invoice_ids[0].partner_id
        elif hasattr(self, 'sale_order_ids') and self.sale_order_ids:
            true_customer = self.sale_order_ids[0].partner_id

        c_name = true_customer.name or self.partner_name or "Customer"
        c_email = true_customer.email or self.partner_email or "customer@example.com"
        c_country = true_customer.country_id.code or "HK"

        name_parts = c_name.split()
        first_name = name_parts[0]
        last_name = name_parts[-1] if len(name_parts) > 1 else "User"

        # --- EXTRACT LINE ITEMS (DIVIT OFFICIAL SPEC) ---
        orderItems = []
        
        # 1. Try to find the invoice natively or by reverse-searching the reference
        invoice = self.env['account.move']
        base_ref = self._get_clean_base_reference()
        _logger.info("--- [DEBUG] BASE_REF: %s ---", base_ref)
        if self.invoice_ids:
            invoice = self.invoice_ids[0]
        else:
            invoice = self.env['account.move'].sudo().search([('name', '=', base_ref)], limit=1)

        if invoice:
            _logger.info("--- [DEBUG] FOUND INVOICE FOR LINE ITEMS: %s ---", invoice.name)
            for line in invoice.invoice_line_ids.filtered(lambda l: l.display_type not in ('line_section', 'line_note') and l.price_unit > 0):
                orderItems.append({
                    "itemType": "retail",
                    "itemData": {
                        # Use Internal Reference (SKU) if available, otherwise database ID
                        "productID": line.product_id.default_code or str(line.product_id.id) or "ITEM",
                        "productTitle": (line.product_id.name or line.name or "Item")[:50],
                        "qty": int(line.quantity),
                        "unitPrice": int(line.price_unit * 100),    # Divit expects cents
                        "subtotal": int(line.price_subtotal * 100)  # Divit expects cents
                    }
                })
        
        # 2. Fallback for Sales Orders
        elif hasattr(self, 'sale_order_ids') and self.sale_order_ids:
            for so in self.sale_order_ids:
                for line in so.order_line.filtered(lambda l: not l.display_type and l.price_unit > 0):
                    orderItems.append({
                        "itemType": "retail",
                        "itemData": {
                            "productID": line.product_id.default_code or str(line.product_id.id) or "ITEM",
                            "productTitle": (line.product_id.name or line.name or "Item")[:50],
                            "qty": int(line.product_uom_qty),
                            "unitPrice": int(line.price_unit * 100),
                            "subtotal": int(line.price_subtotal * 100)
                        }
                    })

        _logger.info("--- [DEBUG] EXTRACTED ORDER ITEMS: %s ---", orderItems)

        # --- PREPARE PAYLOAD ---
        order_payload = {
            "totalAmount": {
                "amount": int(self.amount * 100),
                "currency": "HKD"
            },
            "merchantRef": base_ref,
            "webhookSuccess": webhook_url,
            "webhookFailure": webhook_url,
            "webhookEvents": webhook_url,
            "source": "odoo",
            "language": "en"
        }

        # Safely attach orderItems using the official Divit key
        if orderItems:
            order_payload["orderItems"] = orderItems

        payload = {
            "order": order_payload,
            "customer": {
                "email": c_email,
                "firstName": first_name,
                "lastName": last_name,
                "country": c_country
            }
        }  

        headers = {
            'api-key': api_key, 
            'Content-Type': 'application/json'
        }

        _logger.info("--- [DEBUG] OUTBOUND REQUEST DETAILS ---")
        _logger.info("URL: %s", api_endpoint)
        _logger.info("Payload: %s", json.dumps(payload))

        try:
            response = requests.post(api_endpoint, json=payload, headers=headers, timeout=10)
            response.raise_for_status()
            
            response_data = response.json()
            data = response_data.get('data', {})

            divit_order_id = data.get('orderID') 
            if divit_order_id:
                self.provider_reference = divit_order_id
                _logger.info("--- [ID STORED] Transaction %s linked to Divit Order %s ---", base_ref, divit_order_id)
            
            redirect_url = data.get('redirectURI')
            if not redirect_url:
                token = data.get('token')
                if token:
                    base_pay_url = "https://sandbox-payment.divit.dev/paynow" if self.provider_id.state == 'test' else "https://payment.divit.com.hk/paynow"
                    redirect_url = f"{base_pay_url}?token={token}"

            if not redirect_url:
                _logger.error("Divit response missing link data: %s", response_data)
                raise UserError(_("Could not retrieve payment link from Divit."))

            _logger.info("--- [API SUCCESS] REDIRECTING TO: %s ---", redirect_url)
            
            return {
                'api_url': redirect_url,
            }

        except Exception as e:
            _logger.error("Divit API Error: %s", str(e))
            raise UserError(_("Communication with Divit failed. Please try again later."))

    # --- INBOUND: Webhook Handling ---
    @api.model
    def _get_tx_from_notification_data(self, provider_code, notification_data):
        tx = super()._get_tx_from_notification_data(provider_code, notification_data)
        if provider_code != 'divit' or tx:
            return tx
            
        # 1. Extract the Divit ID from the webhook. 
        event_data = notification_data.get('eventData', {})
        divit_order_id = event_data.get('OrderID') or event_data.get('orderID')
        
        if not divit_order_id:
            _logger.error("--- Divit: Webhook received without orderID. Payload: %s", notification_data)
            raise ValidationError("Divit: No orderID received in webhook.")
        
        # 2. THE ROBUST SEARCH: Find by the unique ID we stored at creation
        tx = self.search([
            ('provider_reference', '=', divit_order_id), 
            ('provider_code', '=', 'divit')
        ], limit=1)

        if not tx:
            _logger.error("--- Divit: No transaction found for orderID %s ---", divit_id)
            
        return tx

    def _process_notification_data(self, notification_data):
        super()._process_notification_data(notification_data)
        if self.provider_code != 'divit':
            return

        # 1. Check the Event ID
        event = notification_data.get('event', {})
        event_id = event.get('eventId')
        
        _logger.info("--- [WEBHOOK PROCESS] Transaction %s | Event: %s ---", self.reference, event_id)

        if event_id == 2001:
            # Payment Successful
            self._set_done()
        elif event_id in [4000, 4001]:
            # Payment Cancelled or Failed
            self._set_canceled()
        else:
            # Handle unknown events by keeping it in 'pending' or 'error'
            _logger.warning("--- Divit: Received unhandled eventId %s ---", event_id)

    def _post_process(self):
        """
        Override the core post-processing method to prevent Odoo from double-processing 
        Divit transactions when the user returns to the status screen.
        Our webhook controller handles all the accounting natively.
        """
        divit_txs = self.filtered(lambda tx: tx.provider_code == 'divit')
        
        # 1. Skip Divit transactions entirely so the async poller doesn't crash
        if divit_txs:
            _logger.info("--- [POST-PROCESS] Skipping core processing for Divit. Webhook handles accounting. ---")
            
        # 2. Let Odoo handle everything else (Stripe, PayPal, etc.) normally
        super(PaymentTransaction, self - divit_txs)._post_process()