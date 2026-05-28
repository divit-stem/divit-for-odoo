# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import requests
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

class PaymentProviderDivit(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(
        selection_add=[('divit', 'Divit')],
        ondelete={'divit': 'set default'}
    )
    divit_prod_api_key = fields.Char(string="Divit Production API Key", groups='base.group_user', password=True)
    divit_test_api_key = fields.Char(string="Divit Test API Key", groups='base.group_user')
    divit_webhook_secret_key = fields.Char(string="Webhook Secret Key (Prod)", groups='base.group_system')
    divit_test_webhook_secret_key = fields.Char(string="Webhook Secret Key (Test)", groups='base.group_system')

    def _get_code(self):
        """ Returns the code of the provider. Required for Odoo 17+ """
        return 'divit'

    def _divit_make_request(self, payload):
        """ Centralized helper to call Divit API """
        self.ensure_one()
        base_url = 'https://sandbox-api.divit.dev' if self.state == 'test' else 'https://api.divit.com.hk'
        endpoint = f"{base_url}/directpay/o/order"
        
        # As you discovered, the header key must be 'api-key'
        headers = {
            'api-key': self.divit_test_api_key if self.state == 'test' else self.divit_prod_api_key,
            'Content-Type': 'application/json',
        }
        
        _logger.info("--- DIVIT CALL: %s ---", endpoint)
        try:
            response = requests.post(endpoint, json=payload, headers=headers, timeout=10)
            if not response.ok:
                _logger.error("Divit Rejected: %s - %s", response.status_code, response.text)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            _logger.error("Divit Request Exception: %s", str(e))
            raise UserError(_("Communication with Divit failed."))

    @api.model
    def _get_tx_from_notification_data(self, provider_code, notification_data):
        """ Find the transaction during a webhook callback """
        tx = super()._get_tx_from_notification_data(provider_code, notification_data)
        if provider_code != 'divit' or tx:
            return tx

        # Divit sends the ref in eventData -> OrderID or orderID
        event_data = notification_data.get('eventData', {})
        reference = event_data.get('MerchantRef') or event_data.get('merchantRef')
        divit_order_id = event_data.get('OrderID') or event_data.get('orderID')
        
        # if not reference:
        if not divit_order_id:
            raise ValidationError("Divit: Missing OrderID in notification data.")

        # Search for the transaction
        tx = self.env['payment.transaction'].search([
            ('provider_reference', '=', divit_order_id),
            ('provider_code', '=', 'divit')
        ], limit=1)

        if not tx:
            raise ValidationError(f"Divit: Could not find transaction with reference {reference}")
        
        return tx

    def _get_redirect_form_view(self, is_validation=False):
        return self.env.ref('payment_divit.redirect_form')