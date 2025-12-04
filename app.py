import os
from datetime import datetime

from flask import (
    Flask, render_template, request,
    redirect, url_for, session
)
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# -------------------------------------------------
# App & config
# -------------------------------------------------
app = Flask(__name__)
app.secret_key = "change-this-secret-key"

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Database config (SQLite file: app.db in project root)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "app.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Image upload config  -> static/uploads/
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

db = SQLAlchemy(app)
migrate = Migrate(app, db)


# -------------------------------------------------
# Models
# -------------------------------------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)

    listings = db.relationship("Listing", backref="seller", lazy=True)

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Listing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    itemName = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    price = db.Column(db.Float, nullable=False)
    # if image is a local upload: "uploads/filename"
    # if it's a URL: a full https://... string
    image = db.Column(db.String(500))
    datePosted = db.Column(db.DateTime, default=datetime.now, nullable=False)

    seller_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


# -------------------------------------------------
# Helpers
# -------------------------------------------------
def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return User.query.get(user_id)


@app.context_processor
def inject_user():
    """Makes current_user available in ALL templates."""
    return {"current_user": get_current_user()}


# -------------------------------------------------
# Auth routes
# -------------------------------------------------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        error = None

        if not username or not email or not password:
            error = "All fields are required."
        elif User.query.filter_by(username=username).first():
            error = "That username is already taken."
        elif User.query.filter_by(email=email).first():
            error = "That email is already registered."

        if error:
            return render_template("signup.html", error=error)

        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        # Auto-login after signup
        session["user_id"] = user.id
        return redirect(url_for("index"))

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter_by(username=username).first()
        if not user or not user.check_password(password):
            return render_template("login.html", error="Invalid username or password.")

        session["user_id"] = user.id
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# -------------------------------------------------
# Listing routes
# -------------------------------------------------
@app.route("/")
def index():
    """Home page - shows all listings with optional category filter."""
    category_filter = request.args.get("category", "all")

    query = Listing.query.order_by(Listing.datePosted.desc())
    if category_filter != "all":
        query = query.filter_by(category=category_filter)

    listings = query.all()

    return render_template(
        "index.html",
        listings=listings,
        category_filter=category_filter,
    )


@app.route("/profile")
def profile():
    """Profile page - shows user's listings."""
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))

    user_listings = (
        Listing.query.filter_by(seller_id=user.id)
        .order_by(Listing.datePosted.desc())
        .all()
    )

    return render_template("profile.html", listings=user_listings)


@app.route("/post", methods=["GET", "POST"])
def post():
    """Post item page - form to create new listing."""
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))

    if request.method == "POST":
        item_name = request.form.get("itemName")
        description = request.form.get("description")
        category = request.form.get("category")
        price = request.form.get("price")
        image_url = request.form.get("imageUrl", "").strip()

        if not item_name or not description or not category or not price:
            return render_template(
                "post.html", error="Please fill out all required fields."
            )

        try:
            price = float(price)
        except ValueError:
            return render_template("post.html", error="Price must be a number.")

        # Handle file upload
        image_path = None
        file = request.files.get("imageFile")

        if file and file.filename:
            if allowed_file(file.filename):
                filename = secure_filename(file.filename)
                save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
                file.save(save_path)
                # store relative path inside static/
                image_path = f"uploads/{filename}"
            else:
                return render_template(
                    "post.html",
                    error="Unsupported image type. Use png, jpg, jpeg, gif, webp.",
                )
        elif image_url:
            # no file, but URL provided
            image_path = image_url
        else:
            # no image at all, could also set a default placeholder
            image_path = None

        new_item = Listing(
            itemName=item_name,
            description=description,
            category=category,
            price=price,
            seller_id=user.id,
            image=image_path,
        )
        db.session.add(new_item)
        db.session.commit()

        return redirect(url_for("index"))

    return render_template("post.html")


@app.route("/edit/<int:item_id>", methods=["GET", "POST"])
def edit(item_id):
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))

    item = Listing.query.get_or_404(item_id)

    # only the owner can edit
    if item.seller_id != user.id:
        return redirect(url_for("profile"))

    if request.method == "POST":
        item.itemName = request.form.get("itemName")
        item.description = request.form.get("description")
        item.category = request.form.get("category")
        price = request.form.get("price")
        image_url = request.form.get("imageUrl", "").strip()

        try:
            item.price = float(price)
        except (TypeError, ValueError):
            return render_template("edit.html", item=item, error="Price must be numeric.")

        # optional: new file upload
        file = request.files.get("imageFile")
        if file and file.filename:
            if allowed_file(file.filename):
                filename = secure_filename(file.filename)
                save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
                file.save(save_path)
                item.image = f"uploads/{filename}"
            else:
                return render_template(
                    "edit.html",
                    item=item,
                    error="Unsupported image type. Use png, jpg, jpeg, gif, webp.",
                )
        elif image_url:
            item.image = image_url

        db.session.commit()
        return redirect(url_for("profile"))

    return render_template("edit.html", item=item)


@app.route("/delete/<int:item_id>")
def delete(item_id):
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))

    item = Listing.query.get_or_404(item_id)
    if item.seller_id != user.id:
        return redirect(url_for("profile"))

    db.session.delete(item)
    db.session.commit()
    return redirect(url_for("profile"))


if __name__ == "__main__":
    app.run(debug=True)
