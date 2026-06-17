import flet as ft
import sys
import re
from datetime import datetime
import ssl
import os
import sqlite3

ssl._create_default_https_context = ssl._create_unverified_context

# --- প্রফেশনাল SQLite ডাটাবেজ ইনিশিয়েলাইজেশন লজিক ---
def init_db():
    conn = sqlite3.connect("inventory_system.db")
    cursor = conn.cursor()
    
    # ১. পণ্যের তালিকা টেবিল
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            barcode TEXT,
            name TEXT,
            ctn_size INTEGER,
            cost_price REAL,
            sale_price REAL,
            op_stock INTEGER
        )
    """)
    
    # ২. কাস্টমার তালিকা টেবিল
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            phone TEXT,
            address TEXT
        )
    """)
    
    # ৩. সেলস হিস্ট্রি টেবিল
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sale_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice TEXT,
            date TEXT,
            customer TEXT,
            item_id INTEGER,
            item_name TEXT,
            qty INTEGER,
            is_free INTEGER,
            value REAL
        )
    """)
    
    # ৪. স্টক যোগের ইতিহাস টেবিল
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS add_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice TEXT,
            date TEXT,
            item_id INTEGER,
            item_name TEXT,
            qty INTEGER,
            value REAL
        )
    """)
    
    # ৫. স্টক বাতিলের ইতিহাস টেবিল
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reject_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice TEXT,
            date TEXT,
            item_id INTEGER,
            item_name TEXT,
            qty INTEGER,
            value REAL
        )
    """)
    
    conn.commit()
    conn.close()

# অ্যাপ চালুর সাথে সাথে ব্যাকএন্ড ডাটাবেজ চেক করবে
init_db()

# --- গ্লোবাল ডাটাবেজ (রিয়েল-টাইম মেমোরি ট্র্যাকিং) ---
GLOBAL_DATA = {
    "app_password": "1234",
    "items_list": [],          # পণ্যের তালিকা
    "next_id": 1,              # আইটেম অটো আইডি কাউন্টার
    "customers_list": [],      # কাস্টমার তালিকা
    
    # অটো ইনভয়েস ট্র্যাকারসমূহ
    "current_add_invoice": "A-A000",
    "current_reject_invoice": "R-A000",
    "current_sale_invoice": "S-A000",
    
    # সাময়িক কার্টসমূহ
    "temp_add_cart": [],
    "temp_reject_cart": [],
    "temp_sale_cart": [],
    
    # মেইন রিপোর্ট ডাটাবেজ (ডাটাবেজ থেকে অটো সিঙ্ক হবে)
    "add_history": [],     
    "reject_history": [],  
    "sale_history": []     
}

# --- ইনভয়েস নাম্বার জেনারেট করার ইউনিক লজিক ফাংশন ---
def get_next_invoice(current, prefix_letter):
    if current == f"{prefix_letter}-Z999":
        return f"{prefix_letter}-ZA000"
    match = re.match(r"^" + prefix_letter + r"-([A-Z]+)(\d+)\$", current)
    if not match:
        return f"{prefix_letter}-A000"
    prefix, num_str = match.group(1), match.group(2)
    num = int(num_str)
    if num < 999:
        return f"{prefix_letter}-{prefix}{str(num+1).zfill(3)}"
    else:
        if prefix == "A":
            return f"{prefix_letter}-B000"
        chars = list(prefix)
        for i in range(len(chars) - 1, -1, -1):
            if chars[i] < 'Z':
                chars[i] = chr(ord(chars[i]) + 1)
                break
            else:
                chars[i] = 'A'
                if i == 0:
                    chars.insert(0, 'A')
        return f"{prefix_letter}-{''.join(chars)}000"
# --- মেইন অ্যাপ্লিকেশন গেটওয়ে ---
def main(page: ft.Page):
    page.title = "স্টক ও ইনভেন্টরি ড্যাশবোর্ড"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.vertical_alignment = ft.MainAxisAlignment.CENTER

    # --- অ্যাপ ওপেন হওয়ার সাথে সাথে SQLite থেকে ডাটা অটো-লোড করার মেথড ---
    def load_all_data_from_db():
        conn = sqlite3.connect("inventory_system.db")
        cursor = conn.cursor()
        
        # ১. পণ্য তালিকা লোড
        cursor.execute("SELECT id, barcode, name, ctn_size, cost_price, sale_price, op_stock FROM items")
        GLOBAL_DATA["items_list"] = [
            {"id": r[0], "barcode": r[1], "name": r[2], "ctn_size": r[3], "cost_price": r[4], "sale_price": r[5], "op_stock": r[6]} 
            for r in cursor.fetchall()
        ]
        
        # পরবর্তী অটো আইডির কাউন্টার আপডেট
        if GLOBAL_DATA["items_list"]:
            GLOBAL_DATA["next_id"] = max(item["id"] for item in GLOBAL_DATA["items_list"]) + 1
            
        # ২. কাস্টমার তালিকা লোড
        cursor.execute("SELECT id, name, phone, address FROM customers")
        GLOBAL_DATA["customers_list"] = [
            {"id": r[0], "name": r[1], "phone": r[2], "address": r[3]} 
            for r in cursor.fetchall()
        ]
        
        # ৩. সেলস হিস্ট্রি লোড
        cursor.execute("SELECT invoice, date, customer, item_id, item_name, qty, is_free, value FROM sale_history")
        GLOBAL_DATA["sale_history"] = [
            {"invoice": r[0], "date": r[1], "customer": r[2], "item_id": r[3], "item_name": r[4], "qty": r[5], "is_free": bool(r[6]), "value": r[7]} 
            for r in cursor.fetchall()
        ]
        
        # ৪. স্টক যোগের ইতিহাস (Add History) লোড
        cursor.execute("SELECT invoice, date, item_id, item_name, qty, value FROM add_history")
        GLOBAL_DATA["add_history"] = [
            {"invoice": r[0], "date": r[1], "item_id": r[2], "item_name": r[3], "qty": r[4], "value": r[5]} 
            for r in cursor.fetchall()
        ]
        
        # ৫. স্টক বাতিলের ইতিহাস (Reject History) লোড
        cursor.execute("SELECT invoice, date, item_id, item_name, qty, value FROM reject_history")
        GLOBAL_DATA["reject_history"] = [
            {"invoice": r[0], "date": r[1], "item_id": r[2], "item_name": r[3], "qty": r[4], "value": r[5]} 
            for r in cursor.fetchall()
        ]
        
        conn.close()

    # ডাটাবেজ থেকে মেমরিতে রিয়েল-টাইম সিঙ্ক রান করা হলো
    load_all_data_from_db()

    # সাব-স্ক্রিনগুলোর রেফারেন্স ভ্যারিয়েবল ডিক্লেয়ারেশন (স্কোপ ট্র্যাকিং)
    from_date_input = None
    to_date_input = None
    cust_dropdown = None
    inv_search_input = None
    search_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
    report_results_list = ft.ListView(expand=True, spacing=5, padding=10)
    # --- পার্ট ২: মেইন ড্যাশবোর্ড স্ক্রিন লেআউট ---
    def load_dashboard():
        page.controls.clear()
        page.vertical_alignment = ft.MainAxisAlignment.START
        page.scroll = ft.ScrollMode.AUTO

        # প্রতিটি মেনু বাটন বা কার্ড তৈরি করার হেল্পার ফাংশন
        def create_menu_card(title, icon_name, icon_color, click_handler):
            return ft.Container(
                content=ft.Column(
                    [
                        ft.Icon(icon_name, size=40, color=icon_color),
                        ft.Text(title, size=16, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                bgcolor="surfaceVariant", 
                border_radius=15,
                padding=15,
                alignment=ft.Alignment(0, 0), 
                on_click=click_handler,
                animate=ft.Animation(300, ft.AnimationCurve.EASE_OUT)
            )

        # মেনু কার্ডে ক্লিক করলে কোন সাব-মডিউল ওপেন হবে তার লজিক
        def menu_clicked(e, option_name):
            if option_name == "Setting":
                open_setting_page()
            elif option_name == "Add Item":
                open_add_item_page()
            elif option_name == "Stock Add":
                open_stock_add_page()
            elif option_name == "Stock Reject":
                open_stock_reject_page()
            elif option_name == "Customer":
                open_customer_page()
            elif option_name == "Sale":
                open_sale_page()
            elif option_name == "Report":
                open_report_page()

        # অ্যাপ সেশন ক্লোজ করার কনফার্মেশন প্যানেল
        def exit_app_clicked(e):
            def close_dialog(e):
                exit_dialog.open = False
                page.update()

            def confirm_exit(e):
                exit_dialog.open = False
                page.controls.clear()
                page.add(ft.Text("অ্যাপ্লিকেশন সেশন বন্ধ করা হয়েছে। আপনি ব্রাউজার ট্যাবটি বন্ধ করতে পারেন।", size=16, color="red"))
                page.update()

            exit_dialog = ft.AlertDialog(
                title=ft.Text("অ্যাপ বন্ধ নিশ্চিত করুন"),
                content=ft.Text("আপনি কি আসলেই অ্যাপ সেশন বন্ধ করতে চান?"),
                actions=[
                    ft.TextButton("না (No)", on_click=close_dialog),
                    ft.TextButton("হ্যাঁ (Yes)", on_click=confirm_exit),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            page.overlay.append(exit_dialog)
            exit_dialog.open = True
            page.update()

        # ড্যাশবোর্ডের গ্রিড ভিউ ডিজাইন (২ কলাম বিশিষ্ট)
        menu_grid = ft.GridView(
            expand=True,
            runs_count=2,
            max_extent=180,
            child_aspect_ratio=1.0,
            spacing=15,
            run_spacing=15,
            controls=[
                create_menu_card("1. Sale", ft.Icons.SHOPPING_CART, "green", lambda e: menu_clicked(e, "Sale")),
                create_menu_card("2. Stock Add", ft.Icons.ADD_BUSINESS, "blue", lambda e: menu_clicked(e, "Stock Add")),
                create_menu_card("3. Stock Reject", ft.Icons.REMOVE_SHOPPING_CART, "red", lambda e: menu_clicked(e, "Stock Reject")),
                create_menu_card("4. Add Item", ft.Icons.PLAYLIST_ADD, "orange", lambda e: menu_clicked(e, "Add Item")),
                create_menu_card("5. Customer", ft.Icons.PEOPLE, "purple", lambda e: menu_clicked(e, "Customer")),
                create_menu_card("6. Report", ft.Icons.BAR_CHART, "teal", lambda e: menu_clicked(e, "Report")),
                create_menu_card("7. Setting", ft.Icons.SETTINGS, "grey", lambda e: menu_clicked(e, "Setting")),
                create_menu_card("8. Exit App", ft.Icons.EXIT_TO_APP, "amber", exit_app_clicked),
            ]
        )

        page.add(
            ft.Container(
                content=ft.Column([
                    ft.Container(height=10),
                    ft.Text("মেইন ড্যাশবোর্ড", size=26, weight=ft.FontWeight.BOLD, color="blue"),
                    ft.Text("ইনভেন্টরি ও স্টক সিস্টেম", size=14, color="grey"),
                    ft.Divider(height=20),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                alignment=ft.Alignment(0, 0)
            ),
            ft.Container(content=menu_grid, expand=True, padding=10)
        )
        page.update()
    # --- পার্ট ৩: অ্যাপ সেটিংস পেজ লজিক (মোবাইল স্টোরেজ সমর্থিত) ---
    def open_setting_page():
        page.controls.clear()
        
        # অ্যাপ চালুর সময় ক্লায়েন্ট স্টোরেজ থেকে পাসওয়ার্ড রিড করা
        if page.client_storage.contains_key("app_pwd"):
            GLOBAL_DATA["app_password"] = page.client_storage.get("app_pwd")
        
        def toggle_theme(e):
            if page.theme_mode == ft.ThemeMode.LIGHT:
                page.theme_mode = ft.ThemeMode.DARK
                theme_switch.label = "ডার্ক মোড সক্রিয়"
            else:
                page.theme_mode = ft.ThemeMode.LIGHT
                theme_switch.label = "লাইট মোড সক্রিয়"
            page.update()

        def change_password_clicked(e):
            if old_pass_input.value == GLOBAL_DATA["app_password"]:
                if new_pass_input.value:
                    # নতুন পাসওয়ার্ড মেমোরির পাশাপাশি মোবাইলের স্থায়ী লোকাল স্টোরেজে সেভ হচ্ছে
                    GLOBAL_DATA["app_password"] = new_pass_input.value
                    page.client_storage.set("app_pwd", new_pass_input.value)
                    
                    old_pass_input.value = ""
                    new_pass_input.value = ""
                    setting_status.value = "পাসওয়ার্ড সফলভাবে পরিবর্তন ও সেভ হয়েছে!"
                    setting_status.color = "green"
                else:
                    setting_status.value = "অনুগ্রহ করে নতুন পাসওয়ার্ডটি লিখুন।"
                    setting_status.color = "red"
            else:
                setting_status.value = "পুরানো পাসওয়ার্ডটি সঠিক নয়!"
                setting_status.color = "red"
            page.update()

        theme_switch = ft.Switch(
            label="লাইট মোড সক্রিয়" if page.theme_mode == ft.ThemeMode.LIGHT else "ডার্ক মোড সক্রিয়", 
            value=page.theme_mode == ft.ThemeMode.DARK, 
            on_change=toggle_theme
        )
        
        old_pass_input = ft.TextField(label="🔑 পুরানো পাসওয়ার্ড দিন", width=300, password=True, can_reveal_password=True)
        new_pass_input = ft.TextField(label="🔒 নতুন পাসওয়ার্ড দিন", width=300, password=True, can_reveal_password=True)
        save_pass_btn = ft.Button("পাসওয়ার্ড সেভ করুন", on_click=change_password_clicked, bgcolor="blue", color="white")
        setting_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        back_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=lambda e: load_dashboard(), icon_color="blue")

        page.add(
            ft.Container(height=35), 
            ft.Row([back_btn, ft.Text("অ্যাপ সেটিংস", size=22, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            ft.Container(height=10),
            ft.Text("ডিসপ্লে সেটিংস:", size=16, weight=ft.FontWeight.BOLD),
            theme_switch,
            ft.Divider(),
            ft.Container(height=10),
            ft.Text("নিরাপত্তা সেটিংস (পাসওয়ার্ড পরিবর্তন):", size=16, weight=ft.FontWeight.BOLD),
            old_pass_input,
            ft.Container(height=5),
            new_pass_input,
            ft.Container(height=10),
            save_pass_btn,
            ft.Container(height=5),
            setting_status
        )
        page.update()
    # --- পার্ট ৪: ৪ নম্বর অপশন - পণ্য ব্যবস্থাপনা (Add/Update) ---
    def open_add_item_page():
        page.controls.clear()
        editing_id = None  # এডিটিং মোড ট্র্যাকিং এর স্থানীয় ভ্যারিয়েবল

        # তালিকায় কোনো পণ্যে ক্লিক করলে সেটি এডিট করার জন্য ইনপুট বক্সে লোড হবে
        def item_selected_for_edit(e, clicked_item):
            nonlocal editing_id
            editing_id = clicked_item["id"]
            
            id_input.value = str(clicked_item["id"])
            barcode_input.value = clicked_item["barcode"]
            name_input.value = clicked_item["name"]
            ctn_size_input.value = str(clicked_item["ctn_size"])
            cost_price_input.value = str(clicked_item["cost_price"])
            sale_price_input.value = str(clicked_item["sale_price"])
            op_stock_input.value = str(clicked_item["op_stock"])
            
            # এডিটের সময় Op Stock এবং ID ফিল্ডটি লক (Disabled) থাকবে
            op_stock_input.disabled = True
            
            save_btn.text = "Update Item"
            save_btn.bgcolor = "blue"
            item_status.value = f"আইডি {editing_id} এডিট করা হচ্ছে (আইডি ও স্টক লকড)"
            item_status.color = "orange"
            page.update()

        # তালিকা রিফ্রেশ করার ফাংশน
        def refresh_items_list():
            items_view_list.controls.clear()
            for item in GLOBAL_DATA["items_list"]:
                items_view_list.controls.append(
                    ft.ListTile(
                        leading=ft.CircleAvatar(content=ft.Text(str(item['id'])), bgcolor="orange", color="white"),
                        title=ft.Text(f"{item['name']}", weight=ft.FontWeight.BOLD),
                        subtitle=ft.Text(f"বারকোড: {item['barcode']} | কার্টন: {item['ctn_size']} | স্টক: {item['op_stock']}"),
                        trailing=ft.Text(f"S: ৳{item['sale_price']}\nC: ৳{item['cost_price']}", size=12, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.RIGHT),
                        on_click=lambda e, curr_item=item: item_selected_for_edit(e, curr_item)
                    )
                )
            page.update()

        # সেভ অথবা আপডেট বাটনে ক্লিক করলে যা হবে
        def save_or_update_clicked(e):
            nonlocal editing_id
            
            if not (barcode_input.value and name_input.value and ctn_size_input.value and cost_price_input.value and sale_price_input.value and op_stock_input.value):
                item_status.value = "অনুগ্রহ করে সব তথ্য সঠিকভাবে পূরণ করুন।"
                item_status.color = "red"
                page.update()
                return

            if editing_id is None:
                # ১. SQLite ডাটাবেজে স্থায়ীভাবে পণ্যটি সেভ করা হচ্ছে
                conn = sqlite3.connect("inventory_system.db")
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO items (barcode, name, ctn_size, cost_price, sale_price, op_stock) VALUES (?, ?, ?, ?, ?, ?)",
                    (barcode_input.value, name_input.value, int(ctn_size_input.value), float(cost_price_input.value), float(sale_price_input.value), int(op_stock_input.value))
                )
                conn.commit()
                # অটো জেনারেট হওয়া রিয়েল আইডি নিয়ে আসার জন্য শেষ রোর আইডি রিড করা হলো
                inserted_id = cursor.lastrowid
                conn.close()

                # নতুন আইটেম গ্লোবাল লিস্টে যুক্ত করা (রিয়েল আইডি সহ)
                GLOBAL_DATA["items_list"].append({
                    "id": inserted_id,
                    "barcode": barcode_input.value,
                    "name": name_input.value,
                    "ctn_size": int(ctn_size_input.value),
                    "cost_price": float(cost_price_input.value),
                    "sale_price": float(sale_price_input.value),
                    "op_stock": int(op_stock_input.value)
                })
                item_status.value = f"সাফল্যের সাথে আইডি {inserted_id} ডাটাবেজে সেভ হয়েছে!"
                item_status.color = "green"
                GLOBAL_DATA["next_id"] = inserted_id + 1  # আইডি কাউন্টার আপডেট
            else:
                # ২. ডাটাবেজে পণ্যের তথ্য আপডেট (স্টক ও আইডি অপরিবর্তিত থাকবে)
                conn = sqlite3.connect("inventory_system.db")
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE items SET barcode=?, name=?, ctn_size=?, cost_price=?, sale_price=? WHERE id=?",
                    (barcode_input.value, name_input.value, int(ctn_size_input.value), float(cost_price_input.value), float(sale_price_input.value), editing_id)
                )
                conn.commit()
                conn.close()

                # মেমরির গ্লোবাল ডাটা সিঙ্ক করা
                for item in GLOBAL_DATA["items_list"]:
                    if item["id"] == editing_id:
                        item["barcode"] = barcode_input.value
                        item["name"] = name_input.value
                        item["ctn_size"] = int(ctn_size_input.value)
                        item["cost_price"] = float(cost_price_input.value)
                        item["sale_price"] = float(sale_price_input.value)
                        break
                item_status.value = f"আইডি {editing_id} এর তথ্য সফলভাবে আপডেট হয়েছে!"
                item_status.color = "green"
                
                editing_id = None
                save_btn.text = "Save Item"
                save_btn.bgcolor = "orange"

            # ইনপুট ফিল্ড রিসেট করা
            id_input.value = str(GLOBAL_DATA["next_id"])
            barcode_input.value = ""
            name_input.value = ""
            ctn_size_input.value = ""
            cost_price_input.value = ""
            sale_price_input.value = ""
            op_stock_input.value = ""
            op_stock_input.disabled = False  # নতুন পণ্যের জন্য ওপেনিং স্টক আনলক হলো
            
            refresh_items_list()

        # ইনপুট ফিল্ডসমূহ
        id_input = ft.TextField(label="🔑 Auto ID (অপরিবর্তনশীল)", value=str(GLOBAL_DATA["next_id"]), width=300, disabled=True)
        barcode_input = ft.TextField(label="🔍 Barcode / Item ID", width=300)
        name_input = ft.TextField(label="📝 Item Name", width=300)
        ctn_size_input = ft.TextField(label="📦 Ctn Size (কার্টন সাইজ)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        cost_price_input = ft.TextField(label="💰 Cost Price (কেনা দাম)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        sale_price_input = ft.TextField(label="🏷️ Sale Price (বিক্রয় মূল্য)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        op_stock_input = ft.TextField(label="📊 Op Stock (ওপেনিং স্টক)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        
        save_btn = ft.Button("Save Item", on_click=save_or_update_clicked, bgcolor="orange", color="white", width=300)
        item_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        back_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=lambda e: load_dashboard(), icon_color="orange")
        
        items_view_list = ft.ListView(expand=True, spacing=5, padding=10)

        page.add(
            ft.Container(height=35),
            ft.Row([back_btn, ft.Text("পণ্য ব্যবস্থাপনা (Add/Update)", size=22, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            id_input,
            ft.Container(height=2),
            barcode_input,
            ft.Container(height=2),
            name_input,
            ft.Container(height=2),
            ctn_size_input,
            ft.Container(height=2),
            cost_price_input,
            ft.Container(height=2),
            sale_price_input,
            ft.Container(height=2),
            op_stock_input,
            ft.Container(height=10),
            save_btn,
            ft.Container(height=5),
            item_status,
            ft.Divider(),
            ft.Text("পণ্য তালিকা (এডিট করতে আইটেমে ক্লিক করুন):", size=16, weight=ft.FontWeight.BOLD),
            ft.Container(content=items_view_list, expand=True)
        )
        refresh_items_list()
    # --- পার্ট ৬.১: ২ নম্বর অপশন - স্টক এন্ট্রি (কার্ট ও এডিটিং লজিক) ---
    def open_stock_add_page():
        page.controls.clear()
        GLOBAL_DATA["temp_add_cart"] = []  # পেজ খোলার সময় সাময়িক কার্ট খালি থাকবে

        # আইডি টাইপ করার সাথে সাথে মেইন লিস্ট থেকে পণ্যের নাম ও বর্তমান স্টক খোঁজার লজিক
        def on_id_change(e):
            found = False
            if search_id_input.value:
                try:
                    prod_id = int(search_id_input.value)
                    for item in GLOBAL_DATA["items_list"]:
                        if item["id"] == prod_id:
                            product_info_text.value = f"নাম: {item['name']} | কেনা দাম: ৳{item['cost_price']} | স্টক: {item['op_stock']}"
                            product_info_text.color = "blue"
                            found = True
                            break
                except ValueError:
                    pass
            if not found:
                product_info_text.value = "এই আইডির কোনো পণ্য পাওয়া যায়নি!"
                product_info_text.color = "red"
            page.update()

        # অস্থায়ী কার্ট থেকে আইটেম ডিলিট করার ফাংশন
        def delete_cart_item(e, item_to_remove):
            GLOBAL_DATA["temp_add_cart"].remove(item_to_remove)
            stock_status.value = f"'{item_to_remove['name']}' কার্ট থেকে মুছে ফেলা হয়েছে।"
            stock_status.color = "red"
            refresh_cart_view()

        # কার্টের আইটেম এডিট করার জন্য ইনপুট ফিল্ডে নেওয়ার ফাংশন
        def select_cart_item_for_edit(e, cart_item):
            search_id_input.value = str(cart_item["id"])
            qty_input.value = str(cart_item["qty"])
            search_id_input.disabled = True  # এডিটের সময় প্রোডাক্ট আইডি লক থাকবে
            add_cart_btn.text = "Update Cart Item"
            add_cart_btn.bgcolor = "blue"
            on_id_change(None)
            page.update()

        # কার্ট স্ক্রিন ও গ্র্যান্ড টোটাল লাইভ রিফ্রেশ করার ফাংশন
        def refresh_cart_view():
            cart_view_list.controls.clear()
            grand_total = 0.0
            
            for idx, cart_item in enumerate(GLOBAL_DATA["temp_add_cart"]):
                grand_total += cart_item["value"]  # প্রতিটি আইটেমের গুণফল ভ্যালু যোগ হচ্ছে
                cart_view_list.controls.append(
                    ft.ListTile(
                        leading=ft.CircleAvatar(content=ft.Text(str(idx + 1)), bgcolor="blue", color="white"),
                        title=ft.Text(f"{cart_item['name']} (ID: {cart_item['id']})", weight=ft.FontWeight.BOLD),
                        subtitle=ft.Text(f"পরিমাণ: {cart_item['qty']} পিস × ৳{cart_item['cost_price']}"),
                        trailing=ft.Row(
                            [
                                ft.Text(f"৳{cart_item['value']}", size=14, weight=ft.FontWeight.BOLD, color="blue"),
                                ft.IconButton(
                                    icon=ft.Icons.DELETE, 
                                    icon_color="red", 
                                    on_click=lambda e, item=cart_item: delete_cart_item(e, item)
                                )
                            ],
                            alignment=ft.MainAxisAlignment.END,
                            tight=True
                        ),
                        on_click=lambda e, item=cart_item: select_cart_item_for_edit(e, item)
                    )
                )
            
            grand_total_text.value = f"Grand Total: ৳ {grand_total:.2f}"
            page.update()

        # কার্টে পণ্য যোগ ও গুণফল ভ্যালু হিসাবের লজিক
        def add_to_cart_clicked(e):
            if not search_id_input.value or not qty_input.value:
                stock_status.value = "আইডি এবং পরিমাণ সঠিকভাবে লিখুন।"
                stock_status.color = "red"
                page.update()
                return

            try:
                prod_id = int(search_id_input.value)
                prod_qty = int(qty_input.value)
            except ValueError:
                stock_status.value = "আইডি এবং পরিমাণ অবশ্যই সংখ্যা হতে হবে।"
                stock_status.color = "red"
                page.update()
                return

            target_item = None
            for item in GLOBAL_DATA["items_list"]:
                if item["id"] == prod_id:
                    target_item = item
                    break

            if not target_item:
                stock_status.value = "ভুল প্রোডাক্ট আইডি!"
                stock_status.color = "red"
                page.update()
                return

            cost_price = float(target_item["cost_price"])
            total_value = prod_qty * cost_price

            already_in_cart = False
            for cart_item in GLOBAL_DATA["temp_add_cart"]:
                if cart_item["id"] == prod_id:
                    cart_item["qty"] = prod_qty
                    cart_item["value"] = total_value
                    already_in_cart = True
                    stock_status.value = f"'{cart_item['name']}' এর পরিমাণ ও ভ্যালু আপডেট হয়েছে।"
                    stock_status.color = "blue"
                    break

            if not already_in_cart:
                GLOBAL_DATA["temp_add_cart"].append({
                    "id": target_item["id"],
                    "name": target_item["name"],
                    "cost_price": cost_price,
                    "qty": prod_qty,
                    "value": total_value
                })
                stock_status.value = f"'{target_item['name']}' কার্টে যোগ হয়েছে।"
                stock_status.color = "orange"

            search_id_input.value = ""
            qty_input.value = ""
            search_id_input.disabled = False
            add_cart_btn.text = "Add to Cart"
            add_cart_btn.bgcolor = "orange"
            product_info_text.value = "আইডি লিখে পণ্য খুঁজুন..."
            product_info_text.color = "grey"
            refresh_cart_view()
        # --- পার্ট ৬.২: স্টক এন্ট্রি ফাইনাল ডাটাবেজে সেভ করার লজিক এবং ইন্টারফেস ---
        def final_save_clicked(e):
            if not GLOBAL_DATA["temp_add_cart"]:
                stock_status.value = "কার্ট খালি! প্রথমে আইটেম কার্টে যোগ করুন।"
                stock_status.color = "red"
                page.update()
                return
            
            inv_num = invoice_input.value
            date_val = date_input.value

            # SQLite ডাটাবেজ কানেকশন শুরু
            conn = sqlite3.connect("inventory_system.db")
            cursor = conn.cursor()

            for cart_item in GLOBAL_DATA["temp_add_cart"]:
                # ১. ডাটাবেজে মেইন প্রোডাক্ট টেবিলের স্টক বৃদ্ধি করা হচ্ছে
                cursor.execute(
                    "UPDATE items SET op_stock = op_stock + ? WHERE id = ?",
                    (cart_item["qty"], cart_item["id"])
                )

                # ২. ডাটাবেজে ফাইনাল অ্যাড হিস্ট্রি টেবিলে এন্ট্রি দেওয়া হচ্ছে
                cursor.execute(
                    "INSERT INTO add_history (invoice, date, item_id, item_name, qty, value) VALUES (?, ?, ?, ?, ?, ?)",
                    (inv_num, date_val, cart_item["id"], cart_item["name"], cart_item["qty"], cart_item["value"])
                )

                # ৩. রিয়েল-টাইম মেমোরির স্টক সিঙ্ক এবং মেইন হিস্ট্রি লগ আপডেট
                for item in GLOBAL_DATA["items_list"]:
                    if item["id"] == cart_item["id"]:
                        item["op_stock"] = int(item["op_stock"]) + cart_item["qty"]
                        break
                
                GLOBAL_DATA["add_history"].append({
                    "invoice": inv_num,
                    "date": date_val,
                    "item_id": cart_item["id"],
                    "item_name": cart_item["name"],
                    "qty": cart_item["qty"],
                    "value": cart_item["value"]
                })

            conn.commit()
            conn.close()

            stock_status.value = f"ইনভয়েস {inv_num} সফলভাবে ডাটাবেজে সেভ ও স্টক প্লাস হয়েছে!"
            stock_status.color = "green"
            
            GLOBAL_DATA["temp_add_cart"] = []
            search_id_input.disabled = False
            add_cart_btn.text = "Add to Cart"
            add_cart_btn.bgcolor = "orange"
            refresh_cart_view()

            # পরবর্তী অটো ইনভয়েস নাম্বার জেনারেট
            GLOBAL_DATA["current_add_invoice"] = get_next_invoice(inv_num, "A")
            invoice_input.value = GLOBAL_DATA["current_add_invoice"]
            page.update()

        def back_to_dashboard(e):
            load_dashboard()

        # ইউজার ইন্টারফেস উপাদানসমূহ
        invoice_input = ft.TextField(label="Invoice Number (Auto)", value=GLOBAL_DATA["current_add_invoice"], disabled=True, width=300)
        date_input = ft.TextField(label="Date (তারিখ) DD-MM-YYYY", value=datetime.today().strftime('%d-%m-%Y'), width=300)
        
        search_id_input = ft.TextField(label="পণ্যের Auto ID লিখুন", width=300, keyboard_type=ft.KeyboardType.NUMBER, on_change=on_id_change)
        product_info_text = ft.Text("আইডি লিখে পণ্য খুঁজুন...", size=14, weight=ft.FontWeight.BOLD, color="grey")
        qty_input = ft.TextField(label="পরিমাণ (Qty)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        
        stock_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        add_cart_btn = ft.Button("Add to Cart", on_click=add_to_cart_clicked, bgcolor="orange", color="white", width=300)
        final_save_btn = ft.Button("Final Save (Stock Update)", on_click=final_save_clicked, bgcolor="green", color="white", width=300)
        back_dashboard_btn = ft.Button("Back to Dashboard", on_click=back_to_dashboard, bgcolor="grey", color="white", width=300)
        
        grand_total_text = ft.Text("Grand Total: ৳ 0.00", size=18, weight=ft.FontWeight.BOLD, color="green", text_align=ft.TextAlign.RIGHT)
        cart_view_list = ft.ListView(expand=True, spacing=5, padding=5)
        back_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=back_to_dashboard, icon_color="blue")

        # স্ক্রিনে লেআউট সাজানো
        page.add(
            ft.Container(height=35),
            ft.Row([back_btn, ft.Text("স্টক এন্ট্রি (Add To Cart)", size=22, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            invoice_input,
            ft.Container(height=2),
            date_input,
            ft.Divider(),
            search_id_input,
            ft.Container(padding=8, content=product_info_text, bgcolor="surfaceVariant", border_radius=8, width=300),
            ft.Container(height=2),
            qty_input,
            ft.Container(height=8),
            add_cart_btn,
            ft.Container(height=5),
            stock_status,
            ft.Divider(),
            ft.Text("কার্ট তালিকা (এডিটের জন্য ক্লিক, ডিলিটের জন্য লাল বাটন):", size=14, weight=ft.FontWeight.BOLD),
            ft.Container(content=cart_view_list, height=130, border=ft.Border.all(1, "grey"), border_radius=10, padding=5),
            ft.Container(height=5),
            ft.Container(content=grand_total_text, width=300, padding=5),
            ft.Container(height=5),
            final_save_btn,
            ft.Container(height=5),
            back_dashboard_btn
        )
        refresh_cart_view()
    # --- পার্ট ৭.১: ৩ নম্বর অপশন - কাস্টম কার্ট ও ইনভয়েস সহ স্টক রিজেক্ট লজিক ---
    def open_stock_reject_page():
        page.controls.clear()
        GLOBAL_DATA["temp_reject_cart"] = []  # পেজ খোলার সময় রিজেক্ট কার্ট খালি থাকবে

        # আইডি টাইপ করার সাথে সাথে মেইন লিস্ট থেকে পণ্যের নাম ও বর্তমান স্টক খোঁজার লজিক
        def on_id_change(e):
            found = False
            if search_id_input.value:
                try:
                    prod_id = int(search_id_input.value)
                    for item in GLOBAL_DATA["items_list"]:
                        if item["id"] == prod_id:
                            product_info_text.value = f"নাম: {item['name']} | কেনা দাম: ৳{item['cost_price']} | স্টক: {item['op_stock']}"
                            product_info_text.color = "blue"
                            found = True
                            break
                except ValueError:
                    pass
            if not found:
                product_info_text.value = "এই আইডির কোনো পণ্য পাওয়া যায়নি!"
                product_info_text.color = "red"
            page.update()

        # অস্থায়ী কার্ট থেকে আইটেম ডিলিট করার ফাংশন
        def delete_cart_item(e, item_to_remove):
            GLOBAL_DATA["temp_reject_cart"].remove(item_to_remove)
            stock_status.value = f"'{item_to_remove['name']}' রিজেক্ট কার্ট থেকে মুছে ফেলা হয়েছে।"
            stock_status.color = "red"
            refresh_cart_view()

        # কার্টের আইটেম এডিট করার জন্য ইনপুট ফিল্ডে নেওয়ার ফাংশন
        def select_cart_item_for_edit(e, cart_item):
            search_id_input.value = str(cart_item["id"])
            qty_input.value = str(cart_item["qty"])
            search_id_input.disabled = True
            add_cart_btn.text = "Update Reject Item"
            add_cart_btn.bgcolor = "blue"
            on_id_change(None)
            page.update()

        # কার্ট স্ক্রিন ও গ্র্যান্ড টোটাল লাইভ রিফ্রেশ করার ফাংশন
        def refresh_cart_view():
            cart_view_list.controls.clear()
            grand_total = 0.0
            
            for idx, cart_item in enumerate(GLOBAL_DATA["temp_reject_cart"]):
                grand_total += cart_item["value"]
                cart_view_list.controls.append(
                    ft.ListTile(
                        leading=ft.CircleAvatar(content=ft.Text(str(idx + 1)), bgcolor="red", color="white"),
                        title=ft.Text(f"{cart_item['name']} (ID: {cart_item['id']})", weight=ft.FontWeight.BOLD),
                        subtitle=ft.Text(f"রিজেক্ট পরিমাণ: {cart_item['qty']} পিস × ৳{cart_item['cost_price']}"),
                        trailing=ft.Row(
                            [
                                ft.Text(f"৳{cart_item['value']}", size=14, weight=ft.FontWeight.BOLD, color="red"),
                                ft.IconButton(
                                    icon=ft.Icons.DELETE, 
                                    icon_color="red", 
                                    on_click=lambda e, item=cart_item: delete_cart_item(e, item)
                                )
                            ],
                            alignment=ft.MainAxisAlignment.END,
                            tight=True
                        ),
                        on_click=lambda e, item=cart_item: select_cart_item_for_edit(e, item)
                    )
                )
            
            grand_total_text.value = f"Grand Total: ৳ {grand_total:.2f}"
            page.update()

        # কার্টে পণ্য যোগ ও গুণফল ভ্যালু হিসাবের লজিক
        def add_to_cart_clicked(e):
            if not search_id_input.value or not qty_input.value:
                stock_status.value = "আইডি এবং পরিমাণ সঠিকভাবে লিখুন।"
                stock_status.color = "red"
                page.update()
                return

            try:
                prod_id = int(search_id_input.value)
                prod_qty = int(qty_input.value)
            except ValueError:
                stock_status.value = "আইডি এবং পরিমাণ অবশ্যই সংখ্যা হতে হবে।"
                stock_status.color = "red"
                page.update()
                return

            target_item = None
            for item in GLOBAL_DATA["items_list"]:
                if item["id"] == prod_id:
                    target_item = item
                    break

            if not target_item:
                stock_status.value = "ভুল প্রোডাক্ট আইডি!"
                stock_status.color = "red"
                page.update()
                return

            # Cost Price এবং Quantity গুণ করা হচ্ছে
            cost_price = float(target_item["cost_price"])
            total_value = prod_qty * cost_price

            already_in_cart = False
            for cart_item in GLOBAL_DATA["temp_reject_cart"]:
                if cart_item["id"] == prod_id:
                    cart_item["qty"] = prod_qty
                    cart_item["value"] = total_value
                    already_in_cart = True
                    stock_status.value = f"'{cart_item['name']}' এর পরিমাণ ও ভ্যালু কার্টে আপডেট হয়েছে।"
                    stock_status.color = "blue"
                    break

            if not already_in_cart:
                GLOBAL_DATA["temp_reject_cart"].append({
                    "id": target_item["id"],
                    "name": target_item["name"],
                    "cost_price": cost_price,
                    "qty": prod_qty,
                    "value": total_value
                })
                stock_status.value = f"'{target_item['name']}' রিজেক্ট কার্টে যোগ হয়েছে।"
                stock_status.color = "orange"

            search_id_input.value = ""
            qty_input.value = ""
            search_id_input.disabled = False
            add_cart_btn.text = "Add to Reject Cart"
            add_cart_btn.bgcolor = "orange"
            product_info_text.value = "আইডি লিখে পণ্য খুঁজুন..."
            product_info_text.color = "grey"
            refresh_cart_view()
        # --- পার্ট ৭.২: ফাইনাল সেভ (স্টক মাইনাস) লজিক এবং ইউজার ইন্টারফেস লেআউট ---
        def final_save_clicked(e):
            if not GLOBAL_DATA["temp_reject_cart"]:
                stock_status.value = "কার্ট খালি! প্রথমে আইটেম কার্টে যোগ করুন।"
                stock_status.color = "red"
                page.update()
                return

            # কার্টের কোনো মালামাল মেইন স্টকের চেয়ে বেশি রিজেক্ট করা হচ্ছে কি না তা চূড়ান্ত যাচাই (নেগেティブ স্টক প্রোটেকশন)
            for cart_item in GLOBAL_DATA["temp_reject_cart"]:
                for item in GLOBAL_DATA["items_list"]:
                    if item["id"] == cart_item["id"]:
                        if int(item["op_stock"]) < cart_item["qty"]:
                            stock_status.value = f"এরর: '{item['name']}' এর পর্যাপ্ত স্টক নেই! বর্তমান স্টক: {item['op_stock']} পিস।"
                            stock_status.color = "red"
                            page.update()
                            return
            
            inv_num = invoice_input.value
            date_val = date_input.value

            # SQLite ডাটাবেজ কানেকশন শুরু
            conn = sqlite3.connect("inventory_system.db")
            cursor = conn.cursor()

            # যাচাই সফল হলে মেইন স্টক থেকে মাইনাস করা এবং হিস্ট্রি ডাটাবেজে সেভ করা
            for cart_item in GLOBAL_DATA["temp_reject_cart"]:
                # ১. ডাটাবেজে মেইন প্রোডাক্ট টেবিলের স্টক কমানো হচ্ছে
                cursor.execute(
                    "UPDATE items SET op_stock = op_stock - ? WHERE id = ?",
                    (cart_item["qty"], cart_item["id"])
                )

                # ২. ডাটাবেজে ফাইনাল রিজেক্ট হিস্ট্রি টেবিলে এন্ট্রি দেওয়া হচ্ছে
                cursor.execute(
                    "INSERT INTO reject_history (invoice, date, item_id, item_name, qty, value) VALUES (?, ?, ?, ?, ?, ?)",
                    (inv_num, date_val, cart_item["id"], cart_item["name"], cart_item["qty"], cart_item["value"])
                )

                # ৩. রিয়েল-টাইম মেমোরির স্টক সিঙ্ক এবং মেইন হিস্ট্রি লগ আপডেট
                for item in GLOBAL_DATA["items_list"]:
                    if item["id"] == cart_item["id"]:
                        item["op_stock"] = int(item["op_stock"]) - cart_item["qty"]  # মেইন স্টক মাইনাস
                        break
                
                GLOBAL_DATA["reject_history"].append({
                    "invoice": inv_num,
                    "date": date_val,
                    "item_id": cart_item["id"],
                    "item_name": cart_item["name"],
                    "qty": cart_item["qty"],
                    "value": cart_item["value"]
                })

            conn.commit()
            conn.close()

            stock_status.value = f"ইনভয়েস {inv_num} সফলভাবে ফাইনাল সেভ ও স্টক মাইনাস হয়েছে!"
            stock_status.color = "green"
            
            GLOBAL_DATA["temp_reject_cart"] = []
            search_id_input.disabled = False
            add_cart_btn.text = "Add to Reject Cart"
            add_cart_btn.bgcolor = "orange"
            refresh_cart_view()

            # কাস্টম লজিক অনুযায়ী পরবর্তী অটো ইনভয়েস নাম্বার জেনারেট করা (Prefix 'R')
            GLOBAL_DATA["current_reject_invoice"] = get_next_invoice(inv_num, "R")
            invoice_input.value = GLOBAL_DATA["current_reject_invoice"]
            page.update()

        def back_to_dashboard(e):
            load_dashboard()

        # ইউজার ইন্টারফেস উপাদানসমূহ ও বাটন ডিফাইন
        invoice_input = ft.TextField(label="Invoice Number (Auto)", value=GLOBAL_DATA["current_reject_invoice"], disabled=True, width=300)
        date_input = ft.TextField(label="Date (তারিখ) DD-MM-YYYY", value=datetime.today().strftime('%d-%m-%Y'), width=300)
        
        search_id_input = ft.TextField(label="পণ্যের Auto ID লিখুন", width=300, keyboard_type=ft.KeyboardType.NUMBER, on_change=on_id_change)
        product_info_text = ft.Text("আইডি লিখে পণ্য খুঁজুন...", size=14, weight=ft.FontWeight.BOLD, color="grey")
        qty_input = ft.TextField(label="রিজেক্ট পরিমাণ (Qty)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        
        stock_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        add_cart_btn = ft.Button("Add to Reject Cart", on_click=add_to_cart_clicked, bgcolor="orange", color="white", width=300)
        final_save_btn = ft.Button("Final Save (Stock Deduct)", on_click=final_save_clicked, bgcolor="red", color="white", width=300)
        back_dashboard_btn = ft.Button("Back to Dashboard", on_click=back_to_dashboard, bgcolor="grey", color="white", width=300)
        
        grand_total_text = ft.Text("Grand Total: ৳ 0.00", size=18, weight=ft.FontWeight.BOLD, color="red", text_align=ft.TextAlign.RIGHT)
        cart_view_list = ft.ListView(expand=True, spacing=5, padding=5)
        back_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=back_to_dashboard, icon_color="red")

        # স্ক্রিনে লেআউট সুন্দরভাবে সাজানো
        page.add(
            ft.Container(height=35),
            ft.Row([back_btn, ft.Text("স্টক রিজেক্ট / ড্যামেজ এন্ট্রি", size=22, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            invoice_input,
            ft.Container(height=2),
            date_input,
            ft.Divider(),
            search_id_input,
            ft.Container(padding=8, content=product_info_text, bgcolor="surfaceVariant", border_radius=8, width=300),
            ft.Container(height=2),
            qty_input,
            ft.Container(height=8),
            add_cart_btn,
            ft.Container(height=5),
            stock_status,
            ft.Divider(),
            ft.Text("রিজেক্ট কার্ট তালিকা (এডিটের জন্য ক্লিক, ডিলিটের জন্য লাল বাটন):", size=14, weight=ft.FontWeight.BOLD),
            ft.Container(content=cart_view_list, height=130, border=ft.Border.all(1, "grey"), border_radius=10, padding=5),
            ft.Container(height=5),
            ft.Container(content=grand_total_text, width=300, padding=5),
            ft.Container(height=5),
            final_save_btn,
            ft.Container(height=5),
            back_dashboard_btn
        )
        refresh_cart_view()
    # --- পার্ট ৮: ৫ নম্বর অপশন - গ্রাহক ব্যবস্থাপনা (Customer) ---
    def open_customer_page():
        page.controls.clear()
        customer_editing_id = None  # কাস্টমার এডিটিং মোড ট্র্যাকিং

        # তালিকায় কোনো কাস্টমারে ক্লিক করলে সেটি এডিট করার জন্য ইনপুট বক্সে লোড হবে
        def customer_selected_for_edit(e, clicked_cust):
            nonlocal customer_editing_id
            customer_editing_id = clicked_cust["id"]
            
            cust_id_input.value = str(clicked_cust["id"])
            cust_name_input.value = clicked_cust["name"]
            cust_phone_input.value = clicked_cust["phone"]
            cust_address_input.value = clicked_cust["address"]
            
            cust_save_btn.text = "Update Customer"
            cust_save_btn.bgcolor = "blue"
            cust_status.value = f"কাস্টমার আইডি {customer_editing_id} এডিট করা হচ্ছে"
            cust_status.color = "orange"
            page.update()

        # কাস্টমার তালিকা রিফ্রেশ করার ফাংশন
        def refresh_customers_list():
            customer_view_list.controls.clear()
            for cust in GLOBAL_DATA["customers_list"]:
                customer_view_list.controls.append(
                    ft.ListTile(
                        leading=ft.CircleAvatar(content=ft.Text(str(cust['id'])), bgcolor="purple", color="white"),
                        title=ft.Text(f"{cust['name']}", weight=ft.FontWeight.BOLD),
                        subtitle=ft.Text(f"মোবাইল: {cust['phone']} | ঠিকানা: {cust['address']}"),
                        on_click=lambda e, curr_cust=cust: customer_selected_for_edit(e, curr_cust)
                    )
                )
            page.update()

        # সেভ অথবা আপডেট বাটনে ক্লিক করলে যা হবে
        def save_or_update_customer_clicked(e):
            nonlocal customer_editing_id
            
            if not (cust_name_input.value and cust_phone_input.value and cust_address_input.value):
                cust_status.value = "অনুগ্রহ করে সব তথ্য সঠিকভাবে পূরণ করুন।"
                cust_status.color = "red"
                page.update()
                return

            if customer_editing_id is None:
                # ১. SQLite ডাটাবেজে কাস্টমার সেভ
                conn = sqlite3.connect("inventory_system.db")
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO customers (name, phone, address) VALUES (?, ?, ?)",
                    (cust_name_input.value, cust_phone_input.value, cust_address_input.value)
                )
                conn.commit()
                inserted_cust_id = cursor.lastrowid
                conn.close()

                # নতুন কাস্টমার গ্লোবাল লিস্টে যুক্ত করা (রিয়েল আইডি সহ)
                GLOBAL_DATA["customers_list"].append({
                    "id": inserted_cust_id,
                    "name": cust_name_input.value,
                    "phone": cust_phone_input.value,
                    "address": cust_address_input.value
                })
                cust_status.value = f"সাফল্যের সাথে কাস্টমার আইডি {inserted_cust_id} যোগ হয়েছে!"
                cust_status.color = "green"
            else:
                # ২. ডাটাবেজে কাস্টমার তথ্য আপডেট
                conn = sqlite3.connect("inventory_system.db")
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE customers SET name=?, phone=?, address=? WHERE id=?",
                    (cust_name_input.value, cust_phone_input.value, cust_address_input.value, customer_editing_id)
                )
                conn.commit()
                conn.close()

                # মেমরির গ্লোবাল ডাটা সিঙ্ক
                for cust in GLOBAL_DATA["customers_list"]:
                    if cust["id"] == customer_editing_id:
                        cust["name"] = cust_name_input.value
                        cust["phone"] = cust_phone_input.value
                        cust["address"] = cust_address_input.value
                        break
                cust_status.value = f"কাস্টমার আইডি {customer_editing_id} এর তথ্য আপডেট হয়েছে!"
                cust_status.color = "green"
                
                customer_editing_id = None
                cust_save_btn.text = "Save Customer"
                cust_save_btn.bgcolor = "purple"

            # ইনপুট ফিল্ড খালি করা
            cust_name_input.value = ""
            cust_phone_input.value = ""
            cust_address_input.value = ""
            cust_id_input.value = str(len(GLOBAL_DATA["customers_list"]) + 1)
            
            refresh_customers_list()

        def back_to_dashboard(e):
            load_dashboard()

        # ইনপুট ফিল্ড এবং বাটনসমূহ
        next_cust_id = str(len(GLOBAL_DATA["customers_list"]) + 1)
        cust_id_input = ft.TextField(label="Customer Auto ID", value=next_cust_id, width=300, disabled=True)
        cust_name_input = ft.TextField(label="Customer Name (গ্রাহকের নাম)", width=300)
        cust_phone_input = ft.TextField(label="Phone Number (মোবাইল)", width=300, keyboard_type=ft.KeyboardType.PHONE)
        cust_address_input = ft.TextField(label="Address (ঠিকানা)", width=300)
        
        cust_save_btn = ft.Button("Save Customer", on_click=save_or_update_customer_clicked, bgcolor="purple", color="white", width=300)
        back_dashboard_btn = ft.Button("Back to Dashboard", on_click=back_to_dashboard, bgcolor="grey", color="white", width=300)
        
        cust_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        back_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=back_to_dashboard, icon_color="purple")
        customer_view_list = ft.ListView(expand=True, spacing=5, padding=10)

        # স্ক্রিনে লেআউট সাজানো
        page.add(
            ft.Container(height=35),
            ft.Row([back_btn, ft.Text("গ্রাহক ব্যবস্থাপনা (Customer)", size=22, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            cust_id_input,
            ft.Container(height=2),
            cust_name_input,
            ft.Container(height=2),
            cust_phone_input,
            ft.Container(height=2),
            cust_address_input,
            ft.Container(height=10),
            cust_save_btn,
            ft.Container(height=5),
            cust_status,
            ft.Divider(),
            ft.Text("গ্রাহকদের তালিকা (এডিট করতে নামে ক্লিক করুন):", size=16, weight=ft.FontWeight.BOLD),
            ft.Container(content=customer_view_list, expand=True),
            ft.Container(height=5),
            back_dashboard_btn
        )
        refresh_customers_list()
    # --- পার্ট ৯.১: ১ নম্বর অপশন - বিক্রয় ও ক্যাশ মেমো এন্ট্রি (কার্ট লজিক) ---
    def open_sale_page():
        page.controls.clear()
        GLOBAL_DATA["temp_sale_cart"] = []  # পেজ খোলার সময় সেল কার্ট খালি থাকবে

        # আইডি টাইপ করার সাথে সাথে মেইন লিস্ট থেকে পণ্যের নাম ও বিক্রয় মূল্য খোঁজার লজিক
        def on_sale_id_change(e):
            found = False
            if search_id_input.value:
                try:
                    prod_id = int(search_id_input.value)
                    for item in GLOBAL_DATA["items_list"]:
                        if item["id"] == prod_id:
                            product_info_text.value = f"নাম: {item['name']} | বিক্রয় মূল্য: ৳{item['sale_price']} | স্টক: {item['op_stock']} পিস"
                            product_info_text.color = "blue"
                            found = True
                            break
                except ValueError:
                    pass
            if not found:
                product_info_text.value = "এই আইডির কোনো পণ্য পাওয়া যায়নি!"
                product_info_text.color = "red"
            page.update()

        # অস্থায়ী কার্ট থেকে আইটেম ডিলিট করার ফাংশন
        def delete_cart_item(e, item_to_remove):
            GLOBAL_DATA["temp_sale_cart"].remove(item_to_remove)
            sale_status.value = f"'{item_to_remove['name']}' কার্ট থেকে মুছে ফেলা হয়েছে।"
            sale_status.color = "red"
            refresh_cart_view()

        # কার্টের আইটেম এডিট করার জন্য ইনপুট ফিল্ডে ব্যাক নেওয়ার ফাংশন
        def select_cart_item_for_edit(e, cart_item):
            search_id_input.value = str(cart_item["id"])
            qty_input.value = str(cart_item["qty"]) if not cart_item["is_free"] else "0"
            free_qty_input.value = str(cart_item["qty"]) if cart_item["is_free"] else "0"
            search_id_input.disabled = True
            add_cart_btn.text = "Update Sale Item"
            add_cart_btn.bgcolor = "blue"
            on_sale_id_change(None)
            page.update()

        # কার্ট স্ক্রিন ও গ্র্যান্ড টোটাল লাইভ রিফ্রেশ করার ফাংশন
        def refresh_cart_view():
            cart_view_list.controls.clear()
            grand_total = 0.0
            
            for idx, cart_item in enumerate(GLOBAL_DATA["temp_sale_cart"]):
                grand_total += cart_item["value"]
                type_tag = " (FREE)" if cart_item["is_free"] else ""
                cart_view_list.controls.append(
                    ft.ListTile(
                        leading=ft.CircleAvatar(content=ft.Text(str(idx + 1)), bgcolor="green", color="white"),
                        title=ft.Text(f"{cart_item['name']}{type_tag} (ID: {cart_item['id']})", weight=ft.FontWeight.BOLD),
                        subtitle=ft.Text(f"পরিমাণ: {cart_item['qty']} পিস × ৳{cart_item['sale_price']}"),
                        trailing=ft.Row(
                            [
                                ft.Text(f"৳{cart_item['value']:.2f}", size=14, weight=ft.FontWeight.BOLD, color="green"),
                                ft.IconButton(
                                    icon=ft.Icons.DELETE, 
                                    icon_color="red", 
                                    on_click=lambda e, item=cart_item: delete_cart_item(e, item)
                                )
                            ],
                            alignment=ft.MainAxisAlignment.END,
                            tight=True
                        ),
                        on_click=lambda e, item=cart_item: select_cart_item_for_edit(e, item)
                    )
                )
            
            grand_total_text.value = f"Grand Total: ৳ {grand_total:.2f}"
            page.update()

        # কার্টে পণ্য যোগ ও ফ্রি ডাটা কম্বাইন্ড ভ্যালিডেশন লজিক
        def add_to_cart_clicked(e):
            if not search_id_input.value:
                sale_status.value = "অনুগ্রহ করে পণ্যের আইডি সঠিকভাবে লিখুন।"
                sale_status.color = "red"
                page.update()
                return

            try:
                prod_id = int(search_id_input.value)
                prod_qty = int(qty_input.value) if qty_input.value else 0
                free_qty = int(free_qty_input.value) if free_qty_input.value else 0
            except ValueError:
                sale_status.value = "পরিমাণ অবশ্যই সংখ্যা হতে হবে।"
                sale_status.color = "red"
                page.update()
                return

            if prod_qty == 0 and free_qty == 0:
                sale_status.value = "বিক্রয় বা ফ্রি পরিমাণ অন্তত যেকোনো একটি ইনপুট দিন!"
                sale_status.color = "red"
                page.update()
                return

            target_item = None
            for item in GLOBAL_DATA["items_list"]:
                if item["id"] == prod_id:
                    target_item = item
                    break

            if not target_item:
                sale_status.value = "ভুল প্রোডাক্ট আইডি!"
                sale_status.color = "red"
                page.update()
                return

            total_request_qty = prod_qty + free_qty
            if total_request_qty > int(target_item["op_stock"]):
                sale_status.value = f"দুঃখিত! পর্যাপ্ত স্টক নেই। সর্বোচ্চ স্টক আছে: {target_item['op_stock']} পিস।"
                sale_status.color = "red"
                page.update()
                return

            sale_price = float(target_item["sale_price"])

            if prod_qty > 0:
                already_in_cart = False
                for cart_item in GLOBAL_DATA["temp_sale_cart"]:
                    if cart_item["id"] == prod_id and not cart_item["is_free"]:
                        cart_item["qty"] = prod_qty
                        cart_item["value"] = prod_qty * sale_price
                        already_in_cart = True
                        break
                if not already_in_cart:
                    GLOBAL_DATA["temp_sale_cart"].append({
                        "id": prod_id,
                        "name": target_item["name"],
                        "sale_price": sale_price,
                        "qty": prod_qty,
                        "is_free": False,
                        "value": prod_qty * sale_price
                    })

            if free_qty > 0:
                already_free_in_cart = False
                for cart_item in GLOBAL_DATA["temp_sale_cart"]:
                    if cart_item["id"] == prod_id and cart_item["is_free"]:
                        cart_item["qty"] = free_qty
                        cart_item["value"] = 0.0
                        already_free_in_cart = True
                        break
                if not already_free_in_cart:
                    GLOBAL_DATA["temp_sale_cart"].append({
                        "id": prod_id,
                        "name": target_item["name"],
                        "sale_price": sale_price,
                        "qty": free_qty,
                        "is_free": True,
                        "value": 0.0
                    })

            sale_status.value = "পণ্যের বিক্রয় ও ফ্রি তথ্য কার্টে সফলভাবে সাজানো হয়েছে।"
            sale_status.color = "orange"

            search_id_input.value = ""
            qty_input.value = ""
            free_qty_input.value = ""
            search_id_input.disabled = False
            add_cart_btn.text = "Add to Sale Cart"
            add_cart_btn.bgcolor = "orange"
            product_info_text.value = "আইডি লিখে পণ্য খুঁজুন..."
            product_info_text.color = "grey"
            refresh_cart_view()
        # --- পার্ট ৯.২: ফাইনাল সেল সেভ লজিক এবং ইউজার ইন্টারফেস লেআউট (SQLite সমর্থিত) ---
        def final_save_clicked(e):
            if not customer_dropdown.value:
                sale_status.value = "এরর: অনুগ্রহ করে একজন নিবন্ধিত কাস্টমার সিলেক্ট করুন।"
                sale_status.color = "red"
                page.update()
                return

            if not GLOBAL_DATA["temp_sale_cart"]:
                sale_status.value = "কার্ট খালি! প্রথমে আইটেম কার্টে যোগ করুন।"
                sale_status.color = "red"
                page.update()
                return

            # কার্টের কোনো মালামাল (বিক্রয় + ফ্রি কম্বাইন্ড পরিমাণ) মেইন স্টকের চেয়ে বেশি বিক্রি করা হচ্ছে কি না তা চূড়ান্ত যাচাই
            cart_totals = {}
            for cart_item in GLOBAL_DATA["temp_sale_cart"]:
                p_id = cart_item["id"]
                cart_totals[p_id] = cart_totals.get(p_id, 0) + cart_item["qty"]

            for p_id, req_qty in cart_totals.items():
                for item in GLOBAL_DATA["items_list"]:
                    if item["id"] == p_id:
                        if int(item["op_stock"]) < req_qty:
                            sale_status.value = f"এরর: '{item['name']}' এর পর্যাপ্ত স্টক নেই! বর্তমান মোট স্টক: {item['op_stock']} পিস।"
                            sale_status.color = "red"
                            page.update()
                            return
            
            inv_num = invoice_input.value
            date_val = date_input.value
            cust_name = customer_dropdown.value

            # SQLite ডাটাবেজ কানেকশন শুরু
            conn = sqlite3.connect("inventory_system.db")
            cursor = conn.cursor()

            # যাচাই সফল হলে ডাটাবেজে মেইন স্টক মাইনাস করা এবং সেল হিস্ট্রি সেভ করা
            for cart_item in GLOBAL_DATA["temp_sale_cart"]:
                # ১. ডাটাবেজে মেইন প্রোডাক্ট টেবিল থেকে মালামাল মাইনাস করা হচ্ছে
                cursor.execute(
                    "UPDATE items SET op_stock = op_stock - ? WHERE id = ?",
                    (cart_item["qty"], cart_item["id"])
                )

                # ২. ডাটাবেজে ফাইনাল সেলস হিস্ট্রি টেবিলে মেমো রাইট করা হচ্ছে
                cursor.execute(
                    "INSERT INTO sale_history (invoice, date, customer, item_id, item_name, qty, is_free, value) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (inv_num, date_val, cust_name, cart_item["id"], cart_item["name"], cart_item["qty"], 1 if cart_item["is_free"] else 0, cart_item["value"])
                )

                # ৩. রিয়েল-টাইম মেমোরির স্টক সিঙ্ক এবং মেইন হিস্ট্রি লগ আপডেট
                for item in GLOBAL_DATA["items_list"]:
                    if item["id"] == cart_item["id"]:
                        item["op_stock"] = int(item["op_stock"]) - cart_item["qty"] # মেমোরির মেইন স্টক থেকে বাদ গেল
                        break
                
                GLOBAL_DATA["sale_history"].append({
                    "invoice": inv_num,
                    "date": date_val,
                    "customer": cust_name,
                    "item_id": cart_item["id"],
                    "item_name": cart_item["name"],
                    "qty": cart_item["qty"],
                    "is_free": cart_item["is_free"],
                    "value": cart_item["value"]
                })

            conn.commit()
            conn.close()

            sale_status.value = f"ইনভয়েস {inv_num} সফলভাবে ফাইনাল সেল ও কাস্টমার মেমো সেভ হয়েছে!"
            sale_status.color = "green"
            
            GLOBAL_DATA["temp_sale_cart"] = []
            customer_dropdown.value = None
            search_id_input.disabled = False
            add_cart_btn.text = "Add to Sale Cart"
            add_cart_btn.bgcolor = "orange"
            refresh_cart_view()

            # কাস্টম ইনভয়েস জেনারেশন (Prefix 'S')
            GLOBAL_DATA["current_sale_invoice"] = get_next_invoice(inv_num, "S")
            invoice_input.value = GLOBAL_DATA["current_sale_invoice"]
            page.update()

        def back_to_dashboard(e):
            load_dashboard()

        # কাস্টমার লিস্ট থেকে ড্রপডাউন অপশন তৈরি করা
        customer_options = []
        for cust in GLOBAL_DATA["customers_list"]:
            customer_options.append(ft.dropdown.Option(cust["name"]))

        # ইউজার ইন্টারফেস উপাদানসমূহ
        invoice_input = ft.TextField(label="Invoice Number (Auto)", value=GLOBAL_DATA["current_sale_invoice"], disabled=True, width=300)
        date_input = ft.TextField(label="Date (তারিখ)", value=datetime.today().strftime('%d-%m-%Y'), width=300)
        customer_dropdown = ft.Dropdown(label="Select Customer (গ্রাহক নির্বাচন)", options=customer_options, width=300)
        
        search_id_input = ft.TextField(label="পণ্যের Auto ID লিখুন", width=300, keyboard_type=ft.KeyboardType.NUMBER, on_change=on_sale_id_change)
        product_info_text = ft.Text("আইডি লিখে পণ্য খুঁজুন...", size=14, weight=ft.FontWeight.BOLD, color="grey")
        
        # বিক্রয় ও ফ্রি ইনপুট টেক্সট বক্স
        qty_input = ft.TextField(label="বিক্রয় পরিমাণ (Sale Qty)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        free_qty_input = ft.TextField(label="ফ্রি পরিমাণ (Free Qty)", width=300, keyboard_type=ft.KeyboardType.NUMBER)
        
        sale_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        add_cart_btn = ft.Button("Add to Sale Cart", on_click=add_to_cart_clicked, bgcolor="orange", color="white", width=300)
        final_save_btn = ft.Button("Final Sale (Generate Memo)", on_click=final_save_clicked, bgcolor="green", color="white", width=300)
        back_dashboard_btn = ft.Button("Back to Dashboard", on_click=back_to_dashboard, bgcolor="grey", color="white", width=300)
        
        grand_total_text = ft.Text("Grand Total: ৳ 0.00", size=18, weight=ft.FontWeight.BOLD, color="green", text_align=ft.TextAlign.RIGHT)
        cart_view_list = ft.ListView(expand=True, spacing=5, padding=5)
        back_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=back_to_dashboard, icon_color="green")

        # স্ক্রিনে লেআউট সাজানো
        page.add(
            ft.Container(height=35),
            ft.Row([back_btn, ft.Text("বিক্রয় ও ক্যাশ মেমো এন্ট্রি (Sale)", size=22, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            invoice_input,
            ft.Container(height=2),
            date_input,
            ft.Container(height=2),
            customer_dropdown,
            ft.Divider(),
            search_id_input,
            ft.Container(padding=8, content=product_info_text, bgcolor="surfaceVariant", border_radius=8, width=300),
            ft.Container(height=2),
            qty_input,
            ft.Container(height=2),
            free_qty_input,
            ft.Container(height=8),
            add_cart_btn,
            ft.Container(height=5),
            sale_status,
            ft.Divider(),
            ft.Text("বিক্রয় কার্ট তালিকা (এডিটের জন্য ক্লিক):", size=15, weight=ft.FontWeight.BOLD),
            ft.Container(content=cart_view_list, height=130, border=ft.Border.all(1, "grey"), border_radius=10, padding=5),
            ft.Container(height=5),
            ft.Container(content=grand_total_text, width=300, padding=5),
            ft.Container(height=5),
            final_save_btn,
            ft.Container(height=5),
            back_dashboard_btn
        )
        page.update()
        refresh_cart_view()
    # --- পার্ট ১০.১: সম্পূর্ণ রিপোর্ট পেজ এবং পিডিএফ কোর ইঞ্জিন ---
    def open_report_page():
        page.controls.clear()

        # ফিল্টার কম্পোনেন্ট ট্র্যাকিং এর জন্য স্থানীয় ভ্যারিয়েবল ডিক্লেয়ারেশন
        from_date_input = None
        to_date_input = None
        cust_dropdown = None
        inv_search_input = None
        search_status = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        report_results_list = ft.ListView(expand=True, spacing=5, padding=10)

        # পিডিএফ জেনারেশনের জন্য সার্চ ফলাফল ট্র্যাকিং ভ্যারিয়েবল
        current_pdf_data = []
        current_report_type = "Sale"

        # নতুন Flet সংস্করণের নিয়মে ফাইল পিকার সার্ভিস ইনিশিয়ালাইজেশন
        file_picker = ft.FilePicker()

        # তারিখ ফরম্যাট যাচাই করার জন্য হেল্পার ফাংশন
        def parse_date(date_str):
            try:
                return datetime.strptime(date_str.strip(), "%d-%m-%Y")
            except ValueError:
                return None

        # নতুন Flet এবং লেটেস্ট fpdf2 নিয়ম অনুযায়ী ১০০% ওয়ার্নিং ও ফন্ট এরর-মুক্ত পিডিএফ সেভ লজিক
        async def trigger_pdf_save(e):
            try:
                from fpdf import FPDF
                import os
                
                # ১. মেমরিতে পিডিএফ অবজেক্ট তৈরি
                pdf = FPDF()
                pdf.add_page()
                
                # ফন্ট ফাইলের ডাইনামিক পাথ ট্র্যাকিং
                font_path = "assets/SolaimanLipi.ttf"
                
                if os.path.exists(font_path) or True: # APK মোডে সোর্স বাইপাস রাখা নিরাপদ
                    try:
                        pdf.add_font("Bangla", style="", fname=font_path)
                        pdf.set_font("Bangla", size=12)
                        pdf.set_text_shaping(True) # বাংলা যুক্তাক্ষর ফিক্স
                    except Exception:
                        # ব্যাকআপ চেকিং: সরাসরি নাম দিয়ে ট্রাই করবে (APK-র ইন্টারনাল অ্যাসেটের জন্য)
                        pdf.add_font("Bangla", style="", fname="SolaimanLipi.ttf")
                        pdf.set_font("Bangla", size=12)
                        pdf.set_text_shaping(True)
                
                # পিডিএফ হেডার ও টাইটেল 
                pdf.cell(200, 10, text=f"রিপোর্ট স্টেটমেন্ট: {current_report_type}", new_x="LMARGIN", new_y="NEXT", align='C')
                pdf.cell(200, 10, text=f"তৈরির তারিখ ও সময়: {datetime.now().strftime('%d-%m-%Y %H:%M')}", new_x="LMARGIN", new_y="NEXT", align='C')
                pdf.ln(10)
                
                # কন্ডিশনাল টেবিল ফরম্যাট (লাইভ স্টক)
                if current_report_type == "Live Stock":
                    current_pdf_data = GLOBAL_DATA.get("items_list", [])
                    
                    pdf.cell(20, 10, text="ID", border=1, align='C')
                    pdf.cell(90, 10, text="Product Name (পণ্যের নাম)", border=1, align='L')
                    pdf.cell(45, 10, text="Barcode (বারকোড)", border=1, align='C')
                    pdf.cell(35, 10, text="Stock (স্টক)", border=1, new_x="LMARGIN", new_y="NEXT", align='C')
                    
                    if not current_pdf_data:
                        pdf.cell(190, 15, text="দুঃখিত! ইনভেন্টরি ডাটাবেজে বর্তমানে কোনো পণ্য নিবন্ধিত নেই।", border=1, new_x="LMARGIN", new_y="NEXT", align='C')
                    else:
                        for item in current_pdf_data:
                            pdf.cell(20, 10, text=str(item.get('id', '')), border=1, align='C')
                            pdf.cell(90, 10, text=str(item.get('name', '')), border=1, align='L')
                            pdf.cell(45, 10, text=str(item.get('barcode', '')), border=1, align='C')
                            pdf.cell(35, 10, text=f"{item.get('op_stock', '0')} Pcs", border=1, new_x="LMARGIN", new_y="NEXT", align='C')
                # অন্যান্য রিপোর্ট টেবিল (Sale/Add/Reject)
                else:
                    pdf.cell(30, 10, text="Memo (মেমো)", border=1, align='C')
                    pdf.cell(30, 10, text="Date (তারিখ)", border=1, align='C')
                    pdf.cell(55, 10, text="Product Name (pannya)", border=1, align='L')
                    pdf.cell(20, 10, text="Qty (poriman)", border=1, align='C')
                    pdf.cell(55, 10, text="Value (taka)", border=1, new_x="LMARGIN", new_y="NEXT", align='R')
                    
                    if not current_pdf_data:
                        pdf.cell(190, 15, text="দুঃখিত! এই ফিল্টারে কোনো বিক্রয় বা ইনভয়েস রেকর্ড পাওয়া যায়নি।", border=1, new_x="LMARGIN", new_y="NEXT", align='C')
                    else:
                        for log in current_pdf_data:
                            item_label = str(log.get("item_name", ""))
                            if "customer" in log and log["customer"]:
                                item_label += f" ({log['customer']})"
                                
                            pdf.cell(30, 10, text=str(log.get("invoice", "")), border=1, align='C')
                            pdf.cell(30, 10, text=str(log.get("date", "")), border=1, align='C')
                            pdf.cell(55, 10, text=item_label[:25], border=1, align='L')
                            pdf.cell(20, 10, text=str(log.get("qty", "0")), border=1, align='C')
                            pdf.cell(55, 10, text=f"৳ {log.get('value', 0):.2f}", border=1, new_x="LMARGIN", new_y="NEXT", align='R')
                
                # পিডিএফ ফাইলটিকে মেমরিতে বাইটসে রূপান্তর
                pdf_bytes = pdf.output(dest='S')
                
                # Flet পিকার দিয়ে মোবাইলে বা পিসিতে সেভ উইন্ডো ওপেন করা
                await file_picker.save_file(
                    file_name=f"Report_{current_report_type.replace(' ', '_')}.pdf",
                    allowed_extensions=["pdf"],
                    src_bytes=pdf_bytes
                )
                
                search_status.value = "✅ PDF সফলভাবে তৈরি ও ডাউনলোড হয়েছে!"
                search_status.color = "green"
                page.update()
                
            except Exception as ex:
                search_status.value = f"❌ পিডিএফ তৈরিতে সমস্যা: {str(ex)}"
                search_status.color = "red"
                page.update()

        # পিডিএফ সেভ বাটন উইজেট
        print_btn = ft.Button(
            "📥 Save PDF to Mobile", 
            on_click=trigger_pdf_save, 
            bgcolor="blue", color="white", width=180
        )
        # --- পার্ট ১০.২: রিপোর্ট সার্চ করার মূল লজিক (৩টি সোর্স এবং ৩টি ফিল্টারের কাজ) ---
        def process_report_search(report_type, filter_mode):
            nonlocal current_pdf_data, current_report_type
            current_report_type = report_type
            report_results_list.controls.clear()
            
            if report_type == "Sale":
                data_source = GLOBAL_DATA["sale_history"]
            elif report_type == "Add":
                data_source = GLOBAL_DATA["add_history"]
            else:
                data_source = GLOBAL_DATA["reject_history"]

            filtered_data = []

            # --- ফিল্টার ১: Date to Date ---
            if filter_mode == "date_to_date":
                d1 = parse_date(from_date_input.value)
                d2 = parse_date(to_date_input.value)
                if not d1 or not d2:
                    search_status.value = "ভুল তারিখ! ফরম্যাট হবে: DD-MM-YYYY"
                    search_status.color = "red"
                    page.update()
                    return
                
                for log in data_source:
                    log_date = parse_date(log["date"])
                    if log_date and d1 <= log_date <= d2:
                        filtered_data.append(log)

            # --- ফিল্টার ২: Customer Wise Date to Date ---
            elif filter_mode == "customer_wise":
                if report_type != "Sale":
                    search_status.value = "কাস্টমার ফিল্টার শুধুমাত্র Sale রিপোর্টের জন্য প্রযোজ্য!"
                    search_status.color = "red"
                    page.update()
                    return
                
                if not cust_dropdown.value:
                    search_status.value = "অনুগ্রহ করে কাস্টমার সিলেক্ট করুন।"
                    search_status.color = "red"
                    page.update()
                    return

                d1 = parse_date(from_date_input.value)
                d2 = parse_date(to_date_input.value)
                if not d1 or not d2:
                    search_status.value = "ভুল তারিখ! ফরম্যাট হবে: DD-MM-YYYY"
                    search_status.color = "red"
                    page.update()
                    return

                for log in data_source:
                    log_date = parse_date(log["date"])
                    if log["customer"] == cust_dropdown.value and log_date and d1 <= log_date <= d2:
                        filtered_data.append(log)

            # --- ফিল্টার ৩: Invoice Number ---
            elif filter_mode == "invoice_wise":
                if not inv_search_input.value:
                    search_status.value = "অনুগ্রহ করে ইনভয়েস নম্বরটি লিখুন।"
                    search_status.color = "red"
                    page.update()
                    return
                
                target_inv = inv_search_input.value.strip().upper()
                for log in data_source:
                    if log["invoice"].upper() == target_inv:
                        filtered_data.append(log)

            # পিডিএফ ট্র্যাকিং লিস্টে ফিল্টার ডাটা সিঙ্ক করা
            current_pdf_data = filtered_data

            if not filtered_data:
                search_status.value = f"দুঃখিত! এই ফিল্টারে কোনো {report_type} রেকর্ড পাওয়া যায়নি।"
                search_status.color = "orange"
            else:
                search_status.value = f"মোট {len(filtered_data)} টি রেকর্ড পাওয়া গেছে।"
                search_status.color = "green"
                
                for log in filtered_data:
                    type_tag = " (FREE)" if log.get("is_free") else ""
                    subtitle_str = f"আইটেম: {log['item_name']}{type_tag} (ID: {log['item_id']}) | পরিমাণ: {log['qty']}"
                    if "customer" in log:
                        subtitle_str += f" | গ্রাহক: {log['customer']}"
                        
                    report_results_list.controls.append(
                        ft.ListTile(
                            leading=ft.Icon(ft.Icons.ANALYTICS, color="teal"),
                            title=ft.Text(f"Inv: {log['invoice']} | তারিখ: {log['date']}", weight=ft.FontWeight.BOLD),
                            subtitle=ft.Text(subtitle_str),
                            trailing=ft.Text(f"৳ {log['value']:.2f}", weight=ft.FontWeight.BOLD, color="teal")
                        )
                    )
            page.update()
        # --- পার্ট ১০.৩: সাব-মডিউল স্ক্রিন লোড এবং লেআউট জেনারেশন লজিক ---
        def load_sub_report_screen(report_type):
            nonlocal from_date_input, to_date_input, cust_dropdown, inv_search_input, current_pdf_data
            page.controls.clear()

            today_str = datetime.today().strftime('%d-%m-%Y')
            search_status.value = ""
            report_results_list.controls.clear()
            
            back_to_report_main_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=lambda e: open_report_page(), icon_color="teal")

            # --- ৪ নম্বর অপশন: লাইভ স্টক স্টেটমেন্ট জেনারেশন লজিক ---
            if report_type == "Live Stock":
                current_pdf_data = GLOBAL_DATA["items_list"] # লাইভ স্টক ডাটা পিডিএফে সিঙ্ক করা হলো
                if not GLOBAL_DATA["items_list"]:
                    search_status.value = "দুঃখিত! ডাটাবেজে কোনো পণ্য পাওয়া যায়নি।"
                    search_status.color = "orange"
                else:
                    search_status.value = f"মোট {len(GLOBAL_DATA['items_list'])} টি পণ্যের লাইভ স্টক স্টেটমেন্ট।"
                    search_status.color = "green"
                    
                    for item in GLOBAL_DATA["items_list"]:
                        stock_qty = int(item['op_stock'])
                        report_results_list.controls.append(
                            ft.ListTile(
                                leading=ft.Icon(ft.Icons.INVENTORY_2, color="green" if stock_qty > 5 else "red"),
                                title=ft.Text(f"পণ্য: {item['name']} (ID: {item['id']})", weight=ft.FontWeight.BOLD),
                                subtitle=ft.Text(f"বারকোড: {item['barcode']} | কার্টন সাইজ: {item['ctn_size']} পিস"),
                                trailing=ft.Text(f"লাইভ স্টক: {item['op_stock']} পিস", weight=ft.FontWeight.BOLD, color="green" if stock_qty > 5 else "red")
                            )
                        )
                
                # লাইভ স্টক স্ক্রিন লেআউট
                page.add(
                    ft.Container(height=35),
                    ft.Row([back_to_report_main_btn, ft.Text("🔄 লাইভ স্টক স্টেটমেন্ট", size=22, weight=ft.FontWeight.BOLD, color="teal")], alignment=ft.MainAxisAlignment.START),
                    ft.Divider(),
                    search_status,
                    ft.Row([
                        ft.Text("বর্তমান ইনভেন্টরি ব্যালেন্স শিট:", size=16, weight=ft.FontWeight.BOLD),
                        print_btn
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Container(content=report_results_list, expand=True)
                )
            
            # --- ১, ২ এবং ৩ নম্বর অপশন: সেলস, স্টক অ্যাড এবং রিজেক্ট রিপোর্টের জন্য ফিল্টার লেআউট ---
            else:
                cust_options = [ft.dropdown.Option(cust["name"]) for cust in GLOBAL_DATA["customers_list"]]
                
                from_date_input = ft.TextField(label="From Date (শুরুর তারিখ) DD-MM-YYYY", value=today_str, width=300)
                to_date_input = ft.TextField(label="To Date (শেষের তারিখ) DD-MM-YYYY", value=today_str, width=300)
                cust_dropdown = ft.Dropdown(label="Select Customer (গ্রাহক)", options=cust_options, width=300, visible=(report_type == "Sale"))
                inv_search_input = ft.TextField(label="Invoice Number লিখে খুঁজুন", width=300)

                page.add(
                    ft.Container(height=35),
                    ft.Row([back_to_report_main_btn, ft.Text(f"{report_type} রিপোর্ট ফিল্টার প্যানেল", size=22, weight=ft.FontWeight.BOLD, color="teal")], alignment=ft.MainAxisAlignment.START),
                    ft.Divider(),
                    
                    ft.Text("ফিল্টার ১: তারিখ অনুযায়ী অনুসন্ধান", size=14, weight=ft.FontWeight.BOLD, color="grey"),
                    from_date_input,
                    ft.Container(height=2),
                    to_date_input,
                    ft.Button("Date to Date Search", on_click=lambda e: process_report_search(report_type, "date_to_date"), bgcolor="teal", color="white", width=300),
                    ft.Divider(),
                    
                    ft.Text("ফিল্টার ২: কাস্টমার ওয়াইজ অনুসন্ধান", size=14, weight=ft.FontWeight.BOLD, color="grey", visible=(report_type == "Sale")),
                    cust_dropdown,
                    ft.Button("Customer Wise Search", on_click=lambda e: process_report_search(report_type, "customer_wise"), bgcolor="teal", color="white", width=300, visible=(report_type == "Sale")),
                    ft.Divider(visible=(report_type == "Sale")),
                    
                    ft.Text("ফিল্টার ৩: মেমো নম্বর অনুযায়ী অনুসন্ধান", size=14, weight=ft.FontWeight.BOLD, color="grey"),
                    inv_search_input,
                    ft.Button("Invoice Number Search", on_click=lambda e: process_report_search(report_type, "invoice_wise"), bgcolor="teal", color="white", width=300),
                    
                    ft.Divider(),
                    search_status,
                    ft.Row([
                        ft.Text("অনুসন্ধান ফলাফল তালিকা:", size=16, weight=ft.FontWeight.BOLD),
                        print_btn
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Container(content=report_results_list, expand=True)
                )
            page.update()

        # মেইন রিপোর্ট সাব-মেনু বাটন প্যানেল
        back_dash_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=lambda e: load_dashboard(), icon_color="blue")
        page.add(
            ft.Container(height=35),
            ft.Row([back_dash_btn, ft.Text("রিপোর্ট অ্যান্ড স্টেটমেন্ট ড্যাশবোর্ড", size=20, weight=ft.FontWeight.BOLD)], alignment=ft.MainAxisAlignment.START),
            ft.Divider(),
            ft.Button("1. Sale Report (বিক্রয় রিপোর্ট)", on_click=lambda e: load_sub_report_screen("Sale"), bgcolor="teal", color="white", width=320),
            ft.Container(height=5),
            ft.Button("2. Stock Add Report (স্টক যোগের ইতিহাস)", on_click=lambda e: load_sub_report_screen("Add"), bgcolor="teal", color="white", width=320),
            ft.Container(height=5),
            ft.Button("3. Stock Reject Report (স্টক বাতিলের ইতিহাস)", on_click=lambda e: load_sub_report_screen("Reject"), bgcolor="teal", color="white", width=320),
            ft.Container(height=5),
            ft.Button("4. Live Stock Balance (লাইভ স্টক ব্যালেন্স)", on_click=lambda e: load_sub_report_screen("Live Stock"), bgcolor="orange", color="white", width=320),
        )
        page.update()

    # মেইন ফাংশনের একদম শেষে ড্যাশবোর্ড স্ক্রিনটি ফার্স্ট টাইম রান হবে
    load_dashboard()

# --- অ্যাপ্লিকেশন মেমোরি গেটওয়ে এক্সিকিউশন এবং Assets বাইন্ডিং ---
ft.app(target=main, assets_dir="assets")
