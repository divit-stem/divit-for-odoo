# Divit FPS Payment Provider for Odoo

[![Odoo Version](https://img.shields.io/badge/Odoo-19.0-purple.svg)](https://www.odoo.com/)
[![License](https://img.shields.io/badge/License-LGPL--3-blue.svg)](https://www.gnu.org/licenses/lgpl-3.0.html)
[![Currency](https://img.shields.io/badge/Currency-HKD%20Only-orange.svg)](#limitations)

Integrate the **Divit Payment Gateway** (FPS / Hong Kong) into your Odoo 19.0 environment. This plugin enables seamless, low-fee, real-time HKD payments via Hong Kong's Faster Payment System (FPS) directly on customer invoices and website sales orders.

Developed by [Divit Limited](https://divit.com.hk). For complete API specifications and developer resources, visit the [Divit Developer Portal](https://developer.divit.com.hk).

---

## Table of Contents
- [Features](#features)
- [Limitations](#limitations)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
  - [1. Payment Provider Setup](#1-payment-provider-setup)
  - [2. Local Development & Webhook Testing](#2-local-development--webhook-testing)
- [Technical Overview](#technical-context)
  - [API Endpoints](#api-endpoints)
  - [Webhook Events](#webhook-events)
- [License](#license)
- [Support](#support)

---

## Features

*   **Hong Kong FPS Localisation:** Tailored specifically for Hong Kong merchants, allowing customers to settle invoices instantly using their preferred mobile banking apps via an auto-generated FPS QR code.
*   **Automated Clearing & Reconciliation:** Automatically provisions a dedicated **Divit Clearing (DVT)** payment journal upon installation via a post-init hook.
*   **Real-Time Webhook Processing:** Instantly captures successful payments from webhooks, automatically transitions invoice states to `Paid`, and applies the green paid ribbon in Odoo.
*   **Double-Processing Prevention:** Safely overrides Odoo's default transaction post-processing mechanism to delegate accounting updates entirely to secure webhook handshakes.
*   **Enhanced Audit & Traceability:** Appends a chatter note directly to the invoice containing a direct link to the transaction inside the **Divit Merchant Admin Portal**.
*   **Developer-Friendly Utilities:** Comprehensive sandbox mode support, detailed payload logging, and built-in integration capabilities for local testing tools like `ngrok`.

---

## Limitations

Before deploying, please note the following platform limitations:
1.  **Currency Restriction:** This integration exclusively supports transactions in **Hong Kong Dollars (HKD)**. Other currencies will be rejected at the API level.
2.  **No Native Refund Support:** The current version of this plugin does not support automated refunds from within the Odoo interface. While Divit provides a robust Refund API, all refunds must currently be processed manually via the [Divit Merchant Admin Portal](https://divit.com.hk).

---

## Prerequisites

*   Odoo **v19.0** (Community or Enterprise).
*   The **Invoicing** (`account`) and **Payment** (`payment`) modules activated.
*   A registered Divit Merchant Account. Sign up or log in at [divit.com.hk](https://divit.com.hk).

---

## Installation

### Standard Installation
1.  Download or `git clone` this repository:
    ```bash
    git clone https://github.com/divit-stem/divit-for-odoo.git
    ```
2.  Copy the `payment_divit` folder (the module) into your custom Odoo addons path (e.g., `/mnt/extra-addons/payment_divit`).
3.  If you are running Odoo inside a Docker container, map the repository path inside your `docker-compose.yml`:
    ```yaml
    volumes:
      - /path/to/divit-for-odoo/payment_divit:/mnt/extra-addons/payment_divit
    ```

### Activating the Module
1.  Log into your Odoo instance as an Administrator.
2.  Go to **Settings** > **General Settings** > scroll down to **Developer Tools** and click **Activate the developer mode**.
3.  Navigate to the **Apps** dashboard.
4.  Remove the default `Apps` search filter, click **Update Apps List** in the top menu, and search for `payment_divit`.
5.  Click **Activate** on the **Divit FPS Payment Provider** module card.
    > [!NOTE]
    > If the module does not appear immediately, restart your Odoo server instance and update the apps list again.

---

## Configuration

### 1. Payment Provider Setup

Secure your Sandbox or Production credentials from the [Divit Merchant Admin Portal](https://divit.com.hk) and configure Odoo:

1.  Navigate to **Invoicing** > **Configuration** > **Payment Providers**.
2.  Locate and select **Divit**.
3.  Set the **State** to:
    *   `Test Mode` (for Sandbox testing).
    *   `Enabled` (for Production live environments).
4.  Under the **Credentials** tab, fill in the following:
    *   **Divit Production API Key** (for production state).
    *   **Divit Test API Key** (for sandbox state).
    *   **Webhook Secret Key (Prod)**.
    *   **Webhook Secret Key (Test)**.
5.  Under the **Configuration** tab, select **Divit Clearing** as the **Payment Journal**.
6.  Set the **State** to **Enabled** and click **Save**.

### 2. Local Development & Webhook Testing

To verify end-to-end payment workflows on a local development instance (`http://localhost:8069`), you must expose your local server to webhooks using a tunneling service like `ngrok`:

1.  Launch `ngrok` on your local Odoo port:
    ```bash
    ngrok http 8069
    ```
2.  In Odoo, navigate to **Settings** > **Technical** > **System Parameters**.
3.  Locate the parameter `web.base.url` and update its value to your active `ngrok` secure HTTPS address (e.g., `https://xxxx-xx-xx.ngrok-free.app`).
4.  Create or verify a system parameter named `web.base.url.freeze` and set its value to `True`. This ensures Odoo does not automatically revert the base URL.
5.  Configure your webhook endpoint URL in your Divit Merchant Dashboard:
    ```
    https://<your-ngrok-subdomain>.ngrok-free.app/payment/divit/webhook
    ```

---

## Technical Context

### API Endpoints

| Environment | Base URL | Endpoint Purpose |
| :--- | :--- | :--- |
| **Sandbox** | `https://sandbox-api.divit.dev` | Order creation and testing (`/directpay/o/order`) |
| **Production** | `https://api.divit.com.hk` | Live production transactions (`/directpay/o/order`) |

### Webhook Events

Webhooks are transmitted asynchronously to `https://your-domain.com/payment/divit/webhook` containing an `event` payload with the following key IDs:

*   `2001` - **Payment Success**: Webhook handler transitions the Odoo payment transaction to `Done` status and marks the invoice as `Paid`.
*   `4000` / `4001` - **Payment Cancelled / Failed**: Webhook handler transitions the transaction to `Canceled` status.

---

## License

This project is open-source and licensed under the **LGPL-3 License**. See [LICENSE](LICENSE) for more details.

---

## Support

For technical inquiries, integration assistance, or custom configurations, please reach out to:
*   **Official Website:** [divit.com.hk](https://divit.com.hk)
*   **Developer Portal:** [developer.divit.com.hk](https://developer.divit.com.hk)
*   **Support Email:** [hello@divit.com.hk](mailto:hello@divit.com.hk)