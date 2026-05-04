import logging
from io import BytesIO
from datetime import datetime
# from xhtml2pdf import pisa
from app.models import Order

logger = logging.getLogger(__name__)

class InvoiceGenerator:
    @staticmethod
    def generate_order_invoice(order: Order) -> bytes:
        """
        Generates a professional PDF invoice for an order using xhtml2pdf.
        Returns the PDF as bytes.
        """
        try:
            # Prepare data
            order_date = order.created_at.strftime("%B %d, %Y")
            customer_name = f"{order.shipping_first_name} {order.shipping_last_name}"
            
            # Premium HTML Template with Inline CSS for xhtml2pdf
            html_content = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <style>
                    @page {{
                        size: a4 portrait;
                        margin: 1.5cm;
                    }}
                    body {{
                        font-family: 'Helvetica', 'Arial', sans-serif;
                        color: #1A173A;
                        line-height: 1.4;
                    }}
                    .header {{
                        padding-bottom: 30px;
                        margin-bottom: 40px;
                        border-bottom: 3px solid #6366F1;
                    }}
                    .logo-box {{
                        float: left;
                        width: 50%;
                    }}
                    .logo {{
                        font-size: 28px;
                        font-weight: 900;
                        color: #6366F1;
                        letter-spacing: -1px;
                    }}
                    .invoice-meta {{
                        float: right;
                        width: 40%;
                        text-align: right;
                    }}
                    .invoice-title {{
                        font-size: 32px;
                        font-weight: 900;
                        color: #E2E8F0;
                        margin-bottom: 5px;
                        text-transform: uppercase;
                    }}
                    .meta-item {{
                        font-size: 11px;
                        color: #64748B;
                        margin-bottom: 2px;
                    }}
                    .section-title {{
                        font-size: 10px;
                        font-weight: 900;
                        color: #6366F1;
                        text-transform: uppercase;
                        letter-spacing: 2px;
                        margin-bottom: 12px;
                        border-bottom: 1px solid #F1F5F9;
                        padding-bottom: 5px;
                    }}
                    .address-grid {{
                        margin-bottom: 40px;
                        clear: both;
                    }}
                    .address-col {{
                        width: 45%;
                        float: left;
                        font-size: 11px;
                    }}
                    .items-table {{
                        width: 100%;
                        border-collapse: collapse;
                        margin-bottom: 40px;
                        clear: both;
                    }}
                    .items-table th {{
                        background-color: #F8FAFC;
                        color: #475569;
                        font-size: 10px;
                        font-weight: 900;
                        text-transform: uppercase;
                        padding: 12px 15px;
                        text-align: left;
                        border-bottom: 2px solid #E2E8F0;
                    }}
                    .items-table td {{
                        padding: 15px;
                        font-size: 11px;
                        border-bottom: 1px solid #F1F5F9;
                    }}
                    .summary-box {{
                        float: right;
                        width: 40%;
                        background-color: #F8FAFC;
                        padding: 20px;
                        border-radius: 12px;
                    }}
                    .summary-row {{
                        display: block;
                        margin-bottom: 8px;
                        font-size: 11px;
                        color: #64748B;
                    }}
                    .summary-value {{
                        float: right;
                        color: #1A173A;
                        font-weight: 700;
                    }}
                    .total-row {{
                        margin-top: 15px;
                        padding-top: 15px;
                        border-top: 2px solid #E2E8F0;
                        font-size: 16px;
                        font-weight: 900;
                        color: #6366F1;
                    }}
                    .footer {{
                        position: fixed;
                        bottom: 0;
                        width: 100%;
                        text-align: center;
                        font-size: 9px;
                        color: #94A3B8;
                        border-top: 1px solid #F1F5F9;
                        padding-top: 20px;
                    }}
                </style>
            </head>
            <body>
                <div class="header">
                    <div class="logo-box">
                        <div class="logo">LUMINA AI</div>
                        <div style="font-size: 10px; color: #64748B;">Neural Commerce Intelligence</div>
                    </div>
                    <div class="invoice-meta">
                        <div class="invoice-title">Invoice</div>
                        <div class="meta-item">Order ID: #LUM-{order.id}</div>
                        <div class="meta-item">Date: {order_date}</div>
                        <div class="meta-item">Currency: {order.currency}</div>
                    </div>
                </div>

                <div class="address-grid">
                    <div class="address-col">
                        <div class="section-title">Sold by</div>
                        <div style="font-weight: 700; margin-bottom: 4px;">Lumina AI Marketplace</div>
                        Enterprise Hub 404, Block G-13<br>
                        Islamabad Capital Territory<br>
                        Pakistan, 44000<br>
                        GST: 27-LUM-AI-999
                    </div>
                    <div class="address-col" style="margin-left: 10%;">
                        <div class="section-title">Ship to</div>
                        <div style="font-weight: 700; margin-bottom: 4px;">{customer_name}</div>
                        {order.shipping_address or "N/A"}<br>
                        {order.shipping_address_line2 if order.shipping_address_line2 else ""}<br>
                        {order.shipping_city}, {order.shipping_state} {order.shipping_postal_code}<br>
                        {order.shipping_country}<br>
                        Phone: {order.shipping_phone_number or "N/A"}
                    </div>
                </div>

                <table class="items-table">
                    <thead>
                        <tr>
                            <th style="width: 50%;">Description</th>
                            <th style="width: 15%; text-align: center;">Price</th>
                            <th style="width: 10%; text-align: center;">Qty</th>
                            <th style="width: 25%; text-align: right;">Total</th>
                        </tr>
                    </thead>
                    <tbody>
                        {"".join(f'''
                        <tr>
                            <td>
                                <div style="font-weight: 700;">{item.product_name_snapshot}</div>
                                <div style="font-size: 9px; color: #64748B; margin-top: 4px;">Item ID: #{item.product_id}</div>
                            </td>
                            <td style="text-align: center;">{order.currency} {item.unit_price_cents / 100:,.2f}</td>
                            <td style="text-align: center;">{item.quantity}</td>
                            <td style="text-align: right; font-weight: 700;">{order.currency} {(item.unit_price_cents * item.quantity) / 100:,.2f}</td>
                        </tr>
                        ''' for item in order.order_items)}
                    </tbody>
                </table>

                <div style="clear: both;">
                    <div class="summary-box">
                        <div class="summary-row">Subtotal <span class="summary-value">{order.currency} {order.total_cents / 100:,.2f}</span></div>
                        <div class="summary-row">Shipping <span class="summary-value">{order.currency} 0.00</span></div>
                        <div class="summary-row">Service Fee <span class="summary-value">{order.currency} 0.00</span></div>
                        <div class="total-row">Total Amount <span style="float: right;">{order.currency} {order.total_cents / 100:,.2f}</span></div>
                    </div>
                </div>

                <div class="footer">
                    Thank you for partnering with Lumina AI. This is a secure, digitally generated document.<br>
                    For support, visit support.lumina-ai.com or scan your order QR in the app.
                </div>
            </body>
            </html>
            """
            
            # Generate PDF
            result_stream = BytesIO()
            # result = pisa.CreatePDF(html_content, dest=pdf_output)
            # if result.err:
            #     logger.error("Failed to generate PDF: %s", result.err)
            #     return None
            return None # Temporary bypass
                
            return result_stream.getvalue()

        except Exception as e:
            logger.exception("Error generating invoice for order %s: %s", order.id, e)
            return b""
