from nicegui import ui

FONT = "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap"
CSS = """
body{font-family:'Plus Jakarta Sans',sans-serif;background:#eef0f8;color:#1b1a3a}
.num{font-variant-numeric:tabular-nums}
.k-side{background:linear-gradient(185deg,#15123b 0%,#2a1d6e 100%);color:#fff}
.k-nav{border-radius:14px;color:#b9b5e6;font-weight:600;padding:6px 14px}
.k-nav:hover{background:rgba(255,255,255,.08);color:#fff}
.k-nav.k-active{background:#fff;color:#2a1d6e;box-shadow:0 8px 20px -8px rgba(0,0,0,.5)}
.k-card{background:#fff;border-radius:22px;box-shadow:0 14px 34px -18px rgba(42,29,110,.35);padding:22px}
.k-hero{border-radius:26px;padding:28px 32px;color:#fff;min-width:300px;
 background:radial-gradient(circle at 85% 10%,#2dd4bf 0,transparent 45%),linear-gradient(135deg,#4f3bff,#2a1d6e)}
.k-icon{width:44px;height:44px;border-radius:14px;display:flex;align-items:center;justify-content:center}
.k-chip{border-radius:999px;padding:2px 12px;font-size:12px;font-weight:700}
.k-Payment{background:#ffe3ea;color:#c2264b}.k-Receipt{background:#d8f6ea;color:#0b7a55}
.k-Contra{background:#dcebff;color:#1d5fc4}.k-Journal{background:#e8e1ff;color:#5136d6}
.k-Sales{background:#d3f5f1;color:#0a7f76}.k-Purchase{background:#fff0d1;color:#a56400}
.k-row{border-radius:14px;padding:10px 14px}.k-row:hover{background:#f4f2ff}
.k-table thead th{font-weight:700;color:#6b68a0;background:#f7f6ff}
.k-table tbody tr:last-child td{font-weight:700}
.k-muted{color:#7b79a8}
"""


def apply():
    ui.add_head_html(f'<link href="{FONT}" rel="stylesheet"><style>{CSS}</style>')
    ui.colors(primary="#5b3df5", secondary="#2a1d6e", accent="#2dd4bf", positive="#12b886", negative="#e5395f")
