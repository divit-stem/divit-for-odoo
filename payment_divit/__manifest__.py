# -*- coding: utf-8 -*-
{
    'name': 'Payment Provider: FPS by divit',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Payment Providers',
    'author': 'divit',
    'website': 'https://divit.com.hk',
    'license': 'LGPL-3',
    'summary': 'Hong Kong FPS on Odoo invoices and website orders: customers pay from their banking app, invoices are marked paid automatically',
    'description': """
FPS by divit adds Hong Kong's Faster Payment System (FPS) as a payment provider in Odoo.
Customers pay invoices and website orders from their own banking app, and invoices are
marked paid automatically by webhook. HKD only. See static/description/index.html.
""",
    'support': 'hello@divit.com.hk',
    'images': ['static/description/cover.png'],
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
