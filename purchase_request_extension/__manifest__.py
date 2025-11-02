# -*- coding: utf-8 -*-
{
    "name": "Purchase Request Extension",
    "summary": """
        Extends the functionality of the Purchase Request module.
    """,
    "author": "DPS-2025",
    "website": "",
    "category": "Purchases",
    "version": "16.0.1.0.0",
    "depends": [
        "purchase_request", 
    ],
    "data": [
        'views/purchase_request_view.xml',
        'views/purchase_request_line_view.xml',
    ],
    "installable": True,
    "application": False,
}