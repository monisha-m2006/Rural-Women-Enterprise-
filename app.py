from flask import Flask, render_template, request, redirect, url_for, flash, session
import sqlite3
import os
import uuid

from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename


app = Flask(__name__)

# SECRET KEY
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "development-secret-key"
)

# PROJECT PATHS
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATABASE = os.path.join(
    BASE_DIR,
    "database",
    "users.db"
)

UPLOAD_FOLDER = os.path.join(
    BASE_DIR,
    "static",
    "uploads"
)

ALLOWED_EXTENSIONS = {
    "png",
    "jpg",
    "jpeg",
    "webp"
}

PRODUCT_CATEGORIES = [
    "Handmade Products",
    "Food Products",
    "Clothing",
    "Home Decor",
    "Beauty Products"
]


# DATABASE CONNECTION
def get_db():

    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row

    return conn


# CREATE DATABASE AND TABLES
def create_database():

    os.makedirs(
        os.path.dirname(DATABASE),
        exist_ok=True
    )

    os.makedirs(
        UPLOAD_FOLDER,
        exist_ok=True
    )

    conn = get_db()

    # USERS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # PRODUCTS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            price REAL NOT NULL,
            description TEXT NOT NULL,
            image TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Other'
        )
    """)

    # CHECK EXISTING PRODUCT COLUMNS
    columns = [
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(products)"
        ).fetchall()
    ]

    # ADD CATEGORY TO OLD DATABASE
    if "category" not in columns:

        conn.execute("""
            ALTER TABLE products
            ADD COLUMN category TEXT NOT NULL DEFAULT 'Other'
        """)

    conn.commit()
    conn.close()


# CREATE DATABASE WHEN APPLICATION STARTS
# This also runs when Gunicorn imports the app.
create_database()


# LOGIN REQUIRED
def login_required():

    if "user_id" not in session:

        flash("Please login first.")
        return False

    return True


# IMAGE VALIDATION
def allowed_file(filename):

    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


# HOME
@app.route("/")
def home():

    return render_template("index.html")


# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        if not name or not email or len(password) < 8:

            flash(
                "Enter valid details. Password must be at least 8 characters."
            )

            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        conn = get_db()

        try:

            conn.execute("""
                INSERT INTO users (name, email, password)
                VALUES (?, ?, ?)
            """, (
                name,
                email,
                hashed_password
            ))

            conn.commit()

            flash(
                "Registration successful! Please login."
            )

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:

            flash("Email already registered.")

            return redirect(url_for("register"))

        finally:

            conn.close()

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        conn = get_db()

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE email = ?
        """, (email,)).fetchone()

        conn.close()

        if user and check_password_hash(
            user["password"],
            password
        ):

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]

            flash("Login successful!")

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.")

        return redirect(url_for("login"))

    return render_template("login.html")


# LOGOUT
@app.route("/logout")
def logout():

    session.clear()

    flash("Logged out successfully.")

    return redirect(url_for("login"))


# DASHBOARD
@app.route("/dashboard")
def dashboard():

    if not login_required():

        return redirect(url_for("login"))

    conn = get_db()

    total_products = conn.execute("""
        SELECT COUNT(*)
        FROM products
        WHERE user_id = ?
    """, (
        session["user_id"],
    )).fetchone()[0]

    # CATEGORY-WISE PRODUCT COUNT
    category_counts = conn.execute("""
        SELECT category, COUNT(*) AS total
        FROM products
        WHERE user_id = ?
        GROUP BY category
        ORDER BY total DESC
    """, (
        session["user_id"],
    )).fetchall()

    conn.close()

    return render_template(
        "dashboard.html",
        total_products=total_products,
        category_counts=category_counts
    )


# MARKETPLACE
@app.route("/marketplace")
def marketplace():

    search = request.args.get(
        "search", ""
    ).strip()

    selected_category = request.args.get(
        "category", ""
    ).strip()

    conn = get_db()

    query = """
        SELECT products.*, users.name AS seller_name
        FROM products
        JOIN users ON products.user_id = users.id
        WHERE 1=1
    """

    params = []

    # SEARCH PRODUCT
    if search:

        query += """
            AND products.product_name LIKE ?
        """

        params.append("%" + search + "%")

    # FILTER CATEGORY
    if selected_category in PRODUCT_CATEGORIES:

        query += """
            AND products.category = ?
        """

        params.append(selected_category)

    query += " ORDER BY products.id DESC"

    products = conn.execute(
        query,
        params
    ).fetchall()

    conn.close()

    return render_template(
        "marketplace.html",
        products=products,
        categories=PRODUCT_CATEGORIES,
        selected_category=selected_category,
        search=search
    )


# MY PRODUCTS
@app.route("/my_products")
def my_products():

    if not login_required():

        return redirect(url_for("login"))

    conn = get_db()

    products = conn.execute("""
        SELECT *
        FROM products
        WHERE user_id = ?
        ORDER BY id DESC
    """, (
        session["user_id"],
    )).fetchall()

    conn.close()

    return render_template(
        "my_products.html",
        products=products
    )


# ADD PRODUCT
@app.route("/add_product", methods=["GET", "POST"])
def add_product():

    if not login_required():

        return redirect(url_for("login"))

    if request.method == "POST":

        product_name = request.form.get(
            "product_name", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        category = request.form.get(
            "category", ""
        ).strip()

        try:

            price = float(
                request.form.get("price", 0)
            )

        except ValueError:

            flash("Enter a valid price.")

            return redirect(url_for("add_product"))

        image = request.files.get("image")

        if (
            not product_name
            or not description
            or price <= 0
            or category not in PRODUCT_CATEGORIES
        ):

            flash("Please enter valid product details.")

            return redirect(url_for("add_product"))

        if not image or image.filename == "":

            flash("Please select a product image.")

            return redirect(url_for("add_product"))

        if not allowed_file(image.filename):

            flash(
                "Only PNG, JPG, JPEG and WEBP images are allowed."
            )

            return redirect(url_for("add_product"))

        extension = secure_filename(
            image.filename
        ).rsplit(".", 1)[1].lower()

        filename = str(uuid.uuid4()) + "." + extension

        image.save(
            os.path.join(
                UPLOAD_FOLDER,
                filename
            )
        )

        conn = get_db()

        conn.execute("""
            INSERT INTO products
            (
                user_id,
                product_name,
                price,
                description,
                image,
                category
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            product_name,
            price,
            description,
            filename,
            category
        ))

        conn.commit()
        conn.close()

        flash("Product added successfully!")

        return redirect(url_for("my_products"))

    return render_template(
        "add_product.html",
        categories=PRODUCT_CATEGORIES
    )


# PRODUCT DETAILS
@app.route("/product/<int:product_id>")
def product_details(product_id):

    conn = get_db()

    product = conn.execute("""
        SELECT products.*,
               users.name AS seller_name,
               users.email AS seller_email
        FROM products
        JOIN users ON products.user_id = users.id
        WHERE products.id = ?
    """, (
        product_id,
    )).fetchone()

    conn.close()

    if product is None:

        flash("Product not found.")

        return redirect(url_for("marketplace"))

    return render_template(
        "product_details.html",
        product=product
    )


# EDIT PRODUCT
@app.route(
    "/edit_product/<int:product_id>",
    methods=["GET", "POST"]
)
def edit_product(product_id):

    if not login_required():

        return redirect(url_for("login"))

    conn = get_db()

    product = conn.execute("""
        SELECT *
        FROM products
        WHERE id = ? AND user_id = ?
    """, (
        product_id,
        session["user_id"]
    )).fetchone()

    if product is None:

        conn.close()

        flash("Product not found.")

        return redirect(url_for("my_products"))

    if request.method == "POST":

        product_name = request.form.get(
            "product_name", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        category = request.form.get(
            "category", ""
        ).strip()

        try:

            price = float(
                request.form.get("price", 0)
            )

        except ValueError:

            conn.close()

            flash("Enter a valid price.")

            return redirect(
                url_for(
                    "edit_product",
                    product_id=product_id
                )
            )

        image = request.files.get("image")

        filename = product["image"]

        if (
            not product_name
            or not description
            or price <= 0
            or category not in PRODUCT_CATEGORIES
        ):

            conn.close()

            flash("Please enter valid product details.")

            return redirect(
                url_for(
                    "edit_product",
                    product_id=product_id
                )
            )

        # UPDATE IMAGE IF NEW IMAGE SELECTED
        if image and image.filename:

            if not allowed_file(image.filename):

                conn.close()

                flash("Invalid image format.")

                return redirect(
                    url_for(
                        "edit_product",
                        product_id=product_id
                    )
                )

            extension = secure_filename(
                image.filename
            ).rsplit(".", 1)[1].lower()

            filename = str(uuid.uuid4()) + "." + extension

            image.save(
                os.path.join(
                    UPLOAD_FOLDER,
                    filename
                )
            )

            old_image_path = os.path.join(
                UPLOAD_FOLDER,
                product["image"]
            )

            if os.path.exists(old_image_path):

                os.remove(old_image_path)

        conn.execute("""
            UPDATE products
            SET product_name = ?,
                price = ?,
                description = ?,
                image = ?,
                category = ?
            WHERE id = ? AND user_id = ?
        """, (
            product_name,
            price,
            description,
            filename,
            category,
            product_id,
            session["user_id"]
        ))

        conn.commit()
        conn.close()

        flash("Product updated successfully!")

        return redirect(url_for("my_products"))

    conn.close()

    return render_template(
        "edit_product.html",
        product=product,
        categories=PRODUCT_CATEGORIES
    )


# DELETE PRODUCT
@app.route(
    "/delete_product/<int:product_id>",
    methods=["POST"]
)
def delete_product(product_id):

    if not login_required():

        return redirect(url_for("login"))

    conn = get_db()

    product = conn.execute("""
        SELECT *
        FROM products
        WHERE id = ? AND user_id = ?
    """, (
        product_id,
        session["user_id"]
    )).fetchone()

    if product:

        conn.execute("""
            DELETE FROM products
            WHERE id = ? AND user_id = ?
        """, (
            product_id,
            session["user_id"]
        ))

        conn.commit()

        image_path = os.path.join(
            UPLOAD_FOLDER,
            product["image"]
        )

        if os.path.exists(image_path):

            os.remove(image_path)

        flash("Product deleted successfully!")

    else:

        flash("Product not found.")

    conn.close()

    return redirect(url_for("my_products"))


# COST CALCULATOR
@app.route(
    "/cost_calculator",
    methods=["GET", "POST"]
)
def cost_calculator():

    if not login_required():

        return redirect(url_for("login"))

    total_cost = None

    if request.method == "POST":

        try:

            raw_material = float(
                request.form.get("raw_material", 0)
            )

            labour = float(
                request.form.get("labour", 0)
            )

            packaging = float(
                request.form.get("packaging", 0)
            )

            other = float(
                request.form.get("other", 0)
            )

            total_cost = (
                raw_material
                + labour
                + packaging
                + other
            )

        except ValueError:

            flash("Please enter valid numbers.")

    return render_template(
        "cost_calculator.html",
        total_cost=total_cost
    )


# PRICE RECOMMENDATION
@app.route(
    "/price_recommendation",
    methods=["GET", "POST"]
)
def price_recommendation():

    if not login_required():

        return redirect(url_for("login"))

    recommended_price = None

    if request.method == "POST":

        try:

            cost = float(
                request.form.get("cost", 0)
            )

            profit = float(
                request.form.get("profit", 0)
            )

            recommended_price = cost + (
                cost * profit / 100
            )

        except ValueError:

            flash("Please enter valid numbers.")

    return render_template(
        "price_recommendation.html",
        recommended_price=recommended_price
    )


# PROFIT AND LOSS
@app.route(
    "/profit_loss",
    methods=["GET", "POST"]
)
def profit_loss():

    if not login_required():

        return redirect(url_for("login"))

    profit = None
    loss = None

    if request.method == "POST":

        try:

            revenue = float(
                request.form.get("revenue", 0)
            )

            cost = float(
                request.form.get("cost", 0)
            )

            result = revenue - cost

            if result >= 0:

                profit = result

            else:

                loss = abs(result)

        except ValueError:

            flash("Please enter valid numbers.")

    return render_template(
        "profit_loss.html",
        profit=profit,
        loss=loss
    )


# SALES PREDICTION
@app.route(
    "/sales_prediction",
    methods=["GET", "POST"]
)
def sales_prediction():

    if not login_required():

        return redirect(url_for("login"))

    prediction = None

    if request.method == "POST":

        try:

            previous_sales = float(
                request.form.get("previous_sales", 0)
            )

            growth = float(
                request.form.get("growth", 0)
            )

            prediction = previous_sales + (
                previous_sales * growth / 100
            )

        except ValueError:

            flash("Please enter valid numbers.")

    return render_template(
        "sales_prediction.html",
        prediction=prediction
    )


# VOICE ASSISTANT
@app.route("/voice_assistant")
def voice_assistant():

    if not login_required():

        return redirect(url_for("login"))

    return render_template("voice_assistant.html")


# PROFILE
@app.route("/profile")
def profile():

    if not login_required():

        return redirect(url_for("login"))

    conn = get_db()

    user = conn.execute("""
        SELECT id, name, email
        FROM users
        WHERE id = ?
    """, (
        session["user_id"],
    )).fetchone()

    conn.close()

    return render_template(
        "profile.html",
        user=user
    )


# EDIT PROFILE
@app.route(
    "/edit_profile",
    methods=["GET", "POST"]
)
def edit_profile():

    if not login_required():

        return redirect(url_for("login"))

    conn = get_db()

    user = conn.execute("""
        SELECT *
        FROM users
        WHERE id = ?
    """, (
        session["user_id"],
    )).fetchone()

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        if not name or not email:

            conn.close()

            flash("Please enter valid details.")

            return redirect(url_for("profile"))

        try:

            conn.execute("""
                UPDATE users
                SET name = ?, email = ?
                WHERE id = ?
            """, (
                name,
                email,
                session["user_id"]
            ))

            conn.commit()

            session["user_name"] = name

            conn.close()

            flash("Profile updated successfully!")

            return redirect(url_for("profile"))

        except sqlite3.IntegrityError:

            conn.close()

            flash("Email already registered.")

            return redirect(url_for("profile"))

    conn.close()

    return render_template(
        "edit_profile.html",
        user=user
    )


# START APPLICATION
if __name__ == "__main__":

    print(
        "RURAL WOMEN ENTERPRISE WEBSITE STARTING..."
    )

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False,
        use_reloader=False
    )