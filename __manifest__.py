# -*- coding: utf-8 -*-
{
    'name': 'Payment Provider: Divit',
    'version': '1.0.0',
    'category': 'Accounting/Payment Providers',
    'author': 'Divit Limited',
    'website': 'https://divit.com.hk',
    'license': 'LGPL-3',
    'summary': 'Integrate your online invoice payments with FPS by divit',
    'description': """
This module implements Divit as a payment provider in Odoo.
""",
    'depends': ['payment', 'account', 'account_payment', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'views/payment_provider_views.xml',
        'views/payment_templates.xml',
        'data/payment_method_data.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'post_init_hook': 'post_init_hook',
}
