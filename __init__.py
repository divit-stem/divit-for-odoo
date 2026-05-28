# -*- coding: utf-8 -*-
import logging
from . import controllers
from . import models

_logger = logging.getLogger(__name__)

def post_init_hook(env):
    _logger.info("--- [Divit] Starting Architecture-Correct Setup ---")
    
    # 0. NUKE BROKEN FRAGMENTS
    env.cr.execute("DELETE FROM account_payment_method_line WHERE name = 'FPS by Divit'")
    env.flush_all()

    # 1. Get or Create the Divit Clearing Journal (DVT)
    journal = env['account.journal'].search([('code', '=', 'DVT')], limit=1)
    if not journal:
        journal = env['account.journal'].create({
            'name': 'Divit Clearing',
            'type': 'bank',
            'code': 'DVT',
            'show_on_dashboard': True,
        })

    # 2. THE FRONTEND METHOD: (For the checkout screen)
    front_method = env.ref('payment_divit.payment_method_divit_fps', raise_if_not_found=False)
    if not front_method:
        front_method = env['payment.method'].search([('code', '=', 'divit_fps')], limit=1)

    if front_method:
        front_method.write({'active': True, 'is_primary': True})

    # 3. THE BACKEND METHOD: (For the Accounting Journal)
    back_method = env['account.payment.method'].search([
        ('code', '=', 'divit_fps'), 
        ('payment_type', '=', 'inbound')
    ], limit=1)
    
    if not back_method:
        back_method = env['account.payment.method'].create({
            'name': 'FPS by Divit', # UPDATED
            'code': 'divit_fps',
            'payment_type': 'inbound', 
        })
        _logger.info("--- [Divit] Created Backend Accounting Method (Inbound) ---")

    # 4. Link the Provider
    provider = env['payment.provider'].search([('code', '=', 'divit')], limit=1)
    if provider and journal:
        provider.journal_id = journal.id
        provider.state = 'test'
        if front_method and front_method not in provider.payment_method_ids:
            provider.write({'payment_method_ids': [(4, front_method.id)]})

    # 5. THE HANDSHAKE: Link the BACKEND method to the Journal
    if back_method and journal:
        existing_line = env['account.payment.method.line'].search([
            ('journal_id', '=', journal.id),
            ('payment_method_id', '=', back_method.id)
        ], limit=1)

        if not existing_line:
            env['account.payment.method.line'].create({
                'name': 'FPS by Divit', # UPDATED
                'payment_method_id': back_method.id,
                'journal_id': journal.id,
            })
            _logger.info("--- [Divit] Successfully Linked Backend Method to Journal ---")

    env.flush_all()
    _logger.info("--- [Divit] Setup Complete ---")

def uninstall_hook(env):
    _logger.info("--- [Divit] Starting Uninstall Cleanup ---")
    back_method = env['account.payment.method'].search([('code', '=', 'divit_fps')], limit=1)
    if back_method:
        lines = env['account.payment.method.line'].search([('payment_method_id', '=', back_method.id)])
        if lines:
            lines.unlink()
    _logger.info("--- [Divit] Cleanup Finished ---")