# Run test on your local site
# lighthouse http://localhost:5000 --view
from flask import Flask, render_template, redirect, url_for, flash, request, session, jsonify, abort, Response
import os
from flask_sqlalchemy import SQLAlchemy # REPLACE SQLALCHEMY WITH PostgreSQL WHEN DEPLOYING TO PRODUCTION
from flask_login import LoginManager, UserMixin, login_user, logout_user, current_user, login_required
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, FloatField, TextAreaField, SelectField, IntegerField, SelectMultipleField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError
try:
    from dotenv import load_dotenv  # type: ignore
except ImportError:
    load_dotenv = lambda *args, **kwargs: None  # type: ignore
    print("WARNING: python-dotenv not installed; .env files will not be loaded.")
from authlib.integrations.flask_client import OAuth
import datetime
from flask_caching import Cache
from functools import wraps
import threading
import requests
import stripe
import paypalrestsdk
import base64
import mimetypes
from flask_mail import Mail, Message
from flask_rq2 import RQ
from typing import Any
import random
import xml.etree.ElementTree as ET
from flask_migrate import Migrate
from sqlalchemy import desc, func
import uuid
try:
    from compress_images import compress_images_parallel # Import the compression function
except ImportError:
    compress_images_parallel = None
    print("WARNING: compress_images_parallel could not be imported.")
try:
    from advanced_recommender import AdvancedRecommenderEngine
except ImportError:
    AdvancedRecommenderEngine = None
    print("WARNING: AdvancedRecommenderEngine could not be imported (missing dependencies?)")
from flask_compress import Compress  # Add compression for better performance
import logging



app = Flask(__name__)
app.jinja_env.add_extension('jinja2.ext.do')
basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv()  # Load environment variables from .env

def get_env(name, default=None):
    """Fetch env var, warn when missing."""
    value = os.getenv(name, default)
    if value is None or str(value).strip() == '':
        placeholder = '<empty default>' if default is None else default
        print(f"WARNING: {name} not set; using default/placeholder: {placeholder}")
        value = default
    return value

SECRET_KEY = get_env('SECRET_KEY', 'dev-secret-change-me')
MAIL_USERNAME = get_env('MAIL_USERNAME')
MAIL_PASSWORD = get_env('MAIL_PASSWORD')
STRIPE_PUBLIC_KEY = get_env('STRIPE_PUBLIC_KEY', '')
STRIPE_SECRET_KEY = get_env('STRIPE_SECRET_KEY', '')
PAYPAL_CLIENT_ID = get_env('PAYPAL_CLIENT_ID', '')
PAYPAL_CLIENT_SECRET = get_env('PAYPAL_CLIENT_SECRET', '')
GEMINI_API_KEY = get_env('GEMINI_API_KEY', '')
SERP_API_KEY = get_env('SERP_API_KEY', '')
ADMIN_PASSWORD = get_env('ADMIN_PASSWORD', 'change-me')

# Check for Vercel environment
IS_VERCEL = os.environ.get('VERCEL') == '1'
if IS_VERCEL:
    DB_PATH = os.path.join('/tmp', 'site.db')
else:
    DB_PATH = os.path.join(basedir, 'site.db')

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + DB_PATH

# Database initialization moved down after db object creation
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = SECRET_KEY
app.config['CACHE_TYPE'] = 'SimpleCache'  # Fallback to SimpleCache for lower latency if Redis is absent
# app.config['CACHE_REDIS_HOST'] = 'localhost' # Commented out
# app.config['CACHE_REDIS_PORT'] = 6379 # Commented out
app.config['CACHE_DEFAULT_TIMEOUT'] = 300
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = MAIL_USERNAME
app.config['MAIL_PASSWORD'] = MAIL_PASSWORD
app.config['RQ_REDIS_URL'] = 'redis://localhost:6379/0'

# Restore db definition
db = SQLAlchemy(app)

# Initialize database on Vercel cold start (moved here so 'db' is defined)
if IS_VERCEL and not os.path.exists(DB_PATH):
    print("Vercel Cold Start: Creating new temporary database...")
    with app.app_context():
        try:
            db.create_all()
            print("Vercel DB created.")
        except Exception as e:
            print(f"Failed to create Vercel DB: {e}")

# OAuth Configurations
app.config['GITHUB_CLIENT_ID'] = os.environ.get('GITHUB_CLIENT_ID', 'YOUR_GITHUB_CLIENT_ID')
app.config['GITHUB_CLIENT_SECRET'] = os.environ.get('GITHUB_CLIENT_SECRET', 'YOUR_GITHUB_CLIENT_SECRET')
app.config['FACEBOOK_CLIENT_ID'] = os.environ.get('FACEBOOK_CLIENT_ID', 'YOUR_FACEBOOK_CLIENT_ID')
app.config['FACEBOOK_CLIENT_SECRET'] = os.environ.get('FACEBOOK_CLIENT_SECRET', 'YOUR_FACEBOOK_CLIENT_SECRET')

migrate = Migrate(app, db)
oauth = OAuth(app)
cache = Cache(app)
mail = Mail(app)
rq = RQ(app)
compress = Compress(app)  # Enable gzip/brotli compression

# Initialize Advanced Recommender Engine with Redis caching (graceful fallback)
try:
    if AdvancedRecommenderEngine:
        recommender = AdvancedRecommenderEngine(db_path=DB_PATH)
        print("✅ Recommender initialized with Redis caching")
    else:
        recommender = None
        print("⚠️ Recommender skipped (class not available)")
except Exception as e:
    recommender = None
    print(f"⚠️ Recommender init error: {e}")

# Register OAuth providers
github = oauth.register(
    name='github',
    client_id=app.config["GITHUB_CLIENT_ID"],
    client_secret=app.config["GITHUB_CLIENT_SECRET"],
    access_token_url='https://github.com/login/oauth/access_token',
    access_token_params=None,
    authorize_url='https://github.com/login/oauth/authorize',
    authorize_params=None,
    api_base_url='https://api.github.com/',
    client_kwargs={'scope': 'user:email'},
) # type: ignore

facebook = oauth.register(
    name='facebook',
    client_id=app.config["FACEBOOK_CLIENT_ID"],
    client_secret=app.config["FACEBOOK_CLIENT_SECRET"],
    access_token_url='https://graph.facebook.com/oauth/access_token',
    access_token_params=None,
    authorize_url='https://www.facebook.com/dialog/oauth',
    authorize_params=None,
    api_base_url='https://graph.facebook.com/',
    client_kwargs={'scope': 'email public_profile'},
) # type: ignore

# Stripe and PayPal configuration
stripe.api_key = STRIPE_SECRET_KEY
if not STRIPE_SECRET_KEY:
    print("WARNING: STRIPE_SECRET_KEY not set; Stripe payments will fail.")

paypalrestsdk.configure({
    "mode": "sandbox", # sandbox or live
    "client_id": PAYPAL_CLIENT_ID,
    "client_secret": PAYPAL_CLIENT_SECRET
})
if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
    print("WARNING: PayPal credentials not set; PayPal payments will fail.")

# Placeholders for EasyPaisa and JazzCash
EASYPAISA_MERCHANT_ID = os.environ.get('EASYPAISA_MERCHANT_ID', 'demo-easypaisa')
JAZZCASH_MERCHANT_ID = os.environ.get('JAZZCASH_MERCHANT_ID', 'demo-jazzcash')

# --- EMAIL SERVICE SETUP ---
# Flask-Mail is configured below for Gmail SMTP. You must set MAIL_USERNAME and MAIL_PASSWORD to a real Gmail address and an App Password.
# If you want to test email, visit /send_test_email in your browser after starting the app.
# If the config is not set, print a warning at startup.
if not app.config['MAIL_USERNAME'] or not app.config['MAIL_PASSWORD']:
    print('WARNING: Flask-Mail is not fully configured. Set MAIL_USERNAME and MAIL_PASSWORD in your app config.')

# --- CACHE HEADERS FOR STATIC ASSETS ---
@app.after_request
def set_cache_headers(response):
    if request.endpoint == 'static' and request.path.startswith('/static/'):
        # Cache static assets for 1 year
        response.headers['Cache-Control'] = 'public, max-age=31536000'
        response.headers['Expires'] = (datetime.datetime.utcnow() + datetime.timedelta(days=365)).strftime('%a, %d %b %Y %H:%M:%S GMT')
    return response

@app.context_processor
def inject_globals():
    cart_items = session.get('cart', {})
    cart_count = sum(cart_items.values())
    
    wishlist_items_list = []
    if current_user.is_authenticated:
        # Perform a direct query to ensure wishlist items are loaded.
        wishlist_items_list = Wishlist.query.filter_by(user_id=current_user.id).all()
    
    return {
        'current_year': datetime.datetime.utcnow().year,
        'cart_count': cart_count,
        'wishlist_items': wishlist_items_list
    }

login_manager = LoginManager(app)
login_manager.login_view = 'login' # type: ignore
login_manager.login_message_category = 'info'

@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    return user

# Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    wishlist_items = db.relationship('Wishlist', back_populates='user', lazy=True, cascade="all, delete-orphan")
    reviews = db.relationship('Review', back_populates='user', lazy=True, cascade="all, delete-orphan")
    orders = db.relationship('Order', back_populates='user', lazy=True, cascade="all, delete-orphan")
    activities = db.relationship('UserActivity', back_populates='user', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'

    def __init__(self, username, email, **kwargs):
        super(User, self).__init__(**kwargs)
        self.username = username
        self.email = email

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    price = db.Column(db.Float, nullable=False)
    original_price = db.Column(db.Float, nullable=True)
    image_url1 = db.Column(db.String(200), nullable=True)
    image_url2 = db.Column(db.String(200), nullable=True)
    image_url3 = db.Column(db.String(200), nullable=True)
    image_url4 = db.Column(db.String(200), nullable=True)
    image_url5 = db.Column(db.String(200), nullable=True)
    image_url6 = db.Column(db.String(200), nullable=True)
    category = db.Column(db.String(50), nullable=False, index=True)
    stock = db.Column(db.Integer, nullable=False, default=10)
    meta_title = db.Column(db.String(180), nullable=True)
    meta_description = db.Column(db.Text, nullable=True)
    image_alt_text = db.Column(db.Text, nullable=True)
    reviews = db.relationship('Review', back_populates='product', lazy=True, cascade="all, delete-orphan")
    wishlisted_by = db.relationship('Wishlist', back_populates='product', lazy=True, cascade="all, delete-orphan")
    activities = db.relationship('UserActivity', back_populates='product', lazy='dynamic')

    @property
    def on_sale(self):
        return self.original_price and self.original_price > self.price

    @property
    def discount_percent(self):
        if self.on_sale:
            return round(((self.original_price - self.price) / self.original_price) * 100)
        return None

    def __repr__(self):
        return f'<Product {self.name}>'

    def average_rating(self):
        if not self.reviews or len(self.reviews) == 0: # type: ignore
            return None
        return round(sum(r.rating for r in self.reviews) / len(self.reviews), 1) # type: ignore

    def review_count(self):
        return len(self.reviews) # type: ignore

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    user = db.relationship('User', back_populates='orders')
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(200), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False)
    zip_code = db.Column(db.String(20), nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    order_date = db.Column(db.DateTime, nullable=False, default=datetime.datetime.utcnow)
    status = db.Column(db.String(20), nullable=False, default='Pending')
    payment_method = db.Column(db.String(30), nullable=True)
    payment_status = db.Column(db.String(30), nullable=True, default='Unpaid')

    def __init__(self, **kwargs):
        super(Order, self).__init__(**kwargs)

class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    order = db.relationship('Order', backref=db.backref('order_items', lazy=True))
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    product = db.relationship('Product')
    quantity = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Float, nullable=False)

    def __init__(self, **kwargs):
        super(OrderItem, self).__init__(**kwargs)

class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    text = db.Column(db.Text, nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    user = db.relationship('User', back_populates='reviews')
    product = db.relationship('Product', back_populates='reviews')

    def __init__(self, **kwargs):
        super(Review, self).__init__(**kwargs)

class Wishlist(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('user_id', 'product_id', name='unique_wishlist_item'),)
    user = db.relationship('User', back_populates='wishlist_items')
    product = db.relationship('Product', back_populates='wishlisted_by', lazy='joined')

    def __init__(self, **kwargs):
        super(Wishlist, self).__init__(**kwargs)

class UserActivity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True) # Can be null for anonymous users
    session_id = db.Column(db.String(128), nullable=True)
    activity_type = db.Column(db.String(50), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=True)
    details = db.Column(db.Text, nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    user = db.relationship('User', back_populates='activities')
    product = db.relationship('Product', back_populates='activities')

    def __init__(self, **kwargs):
        super(UserActivity, self).__init__(**kwargs)

class CustomerSegment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    # Later: potentially add relationships to SegmentRule or dynamic criteria

    def __repr__(self):
        return f'<CustomerSegment {self.name}>'

    def __init__(self, **kwargs):
        super(CustomerSegment, self).__init__(**kwargs)

class Promotion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    discount_percentage = db.Column(db.Float, nullable=False)
    valid_from = db.Column(db.DateTime, nullable=True)
    valid_until = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    minimum_order_value = db.Column(db.Float, nullable=True, default=0.0)
    restricted_payment_methods = db.Column(db.String(255), nullable=True) # Stored as comma-separated string

    def __repr__(self):
        return f"<Promotion {self.name} ({self.code})>"

    def __init__(self, **kwargs):
        super(Promotion, self).__init__(**kwargs)

from flask import g

# Admin login required decorator
def admin_login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('admin_logged_in'):
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated_function

# Forms
@app.route('/admin/run-seo-worker')
@admin_login_required
def run_seo_worker():
    try:
        products = Product.query.all()
        optimized_count = 0
        
        for product in products:
            updated = False
            
            # Generate SEO-optimized meta description
            if not product.meta_description:
                if product.description:
                    # Create compelling meta description with keywords
                    meta_desc = f"Shop {product.name} - {product.description[:100]}... "
                    meta_desc += f"Premium {product.category} available at Luxe E-commerce. "
                    meta_desc += f"Free shipping on orders over $50. Buy now!"
                    product.meta_description = meta_desc[:160]  # SEO limit
                else:
                    product.meta_description = f"Buy {product.name} - Premium {product.category} at Luxe E-commerce. Quality guaranteed, fast shipping!"
                updated = True
            
            # Generate SEO-optimized title
            if not product.meta_title:
                product.meta_title = f"{product.name} | Premium {product.category.title()} | Luxe E-commerce"
                updated = True
            
            # Generate descriptive alt text for images
            if not product.image_alt_text:
                product.image_alt_text = f"{product.name} - Premium {product.category} product image showing quality and style"
                updated = True
            
            # Auto-generate keywords and improve product names for SEO
            if product.name and len(product.name) < 50:  # Only if name is not too long
                # Add some SEO-friendly keywords if they're not already present
                seo_keywords = {
                    'watches': ['luxury', 'premium', 'timepiece', 'elegant'],
                    'perfume': ['fragrance', 'scent', 'premium', 'luxury'],
                    'cosmetics': ['makeup', 'beauty', 'premium', 'professional']
                }
                
                if product.category in seo_keywords:
                    for keyword in seo_keywords[product.category]:
                        if keyword.lower() not in product.name.lower():
                            # Only add if it makes sense and doesn't make name too long
                            if len(product.name + f' {keyword.title()}') < 80:
                                break  # Don't modify the name, just use it for meta content
            
            if updated:
                optimized_count += 1
        
        db.session.commit()
        
        if optimized_count > 0:
            flash(f'SEO Autopilot completed! Optimized {optimized_count} products with meta titles, descriptions, and image alt text. Your site is now more search engine friendly! 🚀', 'success')
        else:
            flash('SEO Autopilot completed! All products already have optimized SEO metadata. Your site is fully optimized! ✨', 'success')
            
    except Exception as e:
        db.session.rollback()
        flash(f'SEO Autopilot encountered an error: {str(e)}. Please try again or contact support.', 'danger')
    return redirect(url_for('admin_dashboard'))

# --- FORMS ---
class RegistrationForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=2, max=20)])
    email = StringField('Email', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Sign Up')

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data).first()
        if user:
            raise ValidationError('That username is taken. Please choose a different one.')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data).first()
        if user:
            raise ValidationError('That email is already registered. Please choose a different one or login.')

class LoginForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired()])
    remember = BooleanField('Remember Me')
    submit = SubmitField('Login')

class CheckoutForm(FlaskForm):
    first_name = StringField('First Name', validators=[DataRequired()])
    last_name = StringField('Last Name', validators=[DataRequired()])
    email = StringField('Email', validators=[DataRequired(), Email()])
    phone = StringField('Phone Number', validators=[DataRequired()])
    address = StringField('Address', validators=[DataRequired()])
    city = StringField('City', validators=[DataRequired()])
    state = StringField('State', validators=[DataRequired()])
    zip_code = StringField('Zip Code', validators=[DataRequired()])
    payment_method = SelectField('Payment Method', choices=[('cod', 'Cash on Delivery'), ('stripe', 'Credit/Debit Card (Stripe)'), ('paypal', 'PayPal'), ('easypaisa', 'EasyPaisa'), ('jazzcash', 'JazzCash')], validators=[DataRequired()])
    promo_code = StringField('Promo Code (Optional)') # New field for promo code
    submit = SubmitField('Place Order')

class ReviewForm(FlaskForm):
    rating = StringField('Rating', validators=[DataRequired()])
    text = StringField('Review', validators=[Length(max=500)])
    submit = SubmitField('Submit Review')

class ProductForm(FlaskForm):
    name = StringField('Product Name', validators=[DataRequired()])
    description = TextAreaField('Description', validators=[DataRequired(), Length(min=10)])
    price = FloatField('Price', validators=[DataRequired()])
    original_price = FloatField('Original Price (optional)')
    image_url1 = StringField('Image URL 1', validators=[DataRequired()])
    image_url2 = StringField('Image URL 2')
    image_url3 = StringField('Image URL 3')
    image_url4 = StringField('Image URL 4')
    image_url5 = StringField('Image URL 5')
    image_url6 = StringField('Image URL 6')
    category = SelectField('Category', choices=[('watches', 'Watches'), ('cosmetics', 'Cosmetics'), ('perfume', 'Perfumes'), ('home', 'Home')], validators=[DataRequired()])
    stock = IntegerField('Stock', validators=[DataRequired()])
    submit = SubmitField('Add Product')

class CustomerSegmentForm(FlaskForm):
    name = StringField('Segment Name', validators=[DataRequired(), Length(min=2, max=100)])
    description = TextAreaField('Description', validators=[Length(max=500)])
    submit = SubmitField('Save Segment')

class PromotionForm(FlaskForm):
    name = StringField('Promotion Name', validators=[DataRequired(), Length(min=2, max=100)])
    code = StringField('Promo Code', validators=[DataRequired(), Length(min=2, max=50)])
    discount_percentage = FloatField('Discount Percentage', validators=[DataRequired()])
    valid_from = StringField('Valid From (YYYY-MM-DD, optional)')
    valid_until = StringField('Valid Until (YYYY-MM-DD, optional)')
    is_active = BooleanField('Is Active')
    minimum_order_value = FloatField('Minimum Order Value (Optional)', default=0.0)
    restricted_payment_methods = SelectMultipleField('Restricted Payment Methods (Optional)', 
                                                  choices=[('cod', 'Cash on Delivery'), 
                                                           ('stripe', 'Credit/Debit Card (Stripe)'), 
                                                           ('paypal', 'PayPal'), 
                                                           ('easypaisa', 'EasyPaisa'), 
                                                           ('jazzcash', 'JazzCash')],
                                                  render_kw={"multiple": "multiple"})
    submit = SubmitField('Save Promotion')

# Routes
@app.route('/')
@app.route('/')
def home():
    import time
    start_time = time.time()
    
    # Cache per-user to avoid leaking personalized recommendations
    cache_key = f"home_{current_user.get_id()}" if current_user.is_authenticated else "home_anonymous"
    cached_response = cache.get(cache_key)
    if cached_response:
        print(f"Server Timing: Cache hit took {time.time() - start_time:.4f}s")
        return cached_response

    products = []
    if current_user.is_authenticated and recommender:
        try:
            rec_start = time.time()
            # Use cached recommendations (Redis)
            recommendations = recommender.get_recommendations_with_cache(
                user_id=current_user.id,
                limit=12
            )
            print(f"Server Timing: Recommender took {time.time() - rec_start:.4f}s")

            if recommendations:
                product_ids = [rec['id'] for rec in recommendations if 'id' in rec]
                products = Product.query.filter(Product.id.in_(product_ids)).all()
                # Sort by recommendation order
                product_dict = {p.id: p for p in products}
                products = [product_dict[pid] for pid in product_ids if pid in product_dict]
            else:
                products = Product.query.limit(12).all()
                
        except Exception as e:
            print(f"Recommendation error: {e}")
            products = Product.query.limit(12).all()
    else:
        # For anonymous users or if recommender is not available
        query_start = time.time()
        products = Product.query.limit(12).all()
        print(f"Server Timing: Database query took {time.time() - query_start:.4f}s")
    
    new_start = time.time()
    new_arrivals = Product.query.order_by(Product.id.desc()).limit(3).all()
    print(f"Server Timing: New arrivals query took {time.time() - new_start:.4f}s")
    
    render_start = time.time()
    response = render_template('home.html', products=products, new_arrivals=new_arrivals, title="Featured Products")
    print(f"Server Timing: Template rendering took {time.time() - render_start:.4f}s")
    
    cache.set(cache_key, response, timeout=300)
    print(f"Server Timing: Total home request took {time.time() - start_time:.4f}s")
    return response

@app.route("/register", methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(username=form.username.data, email=form.email.data)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        flash('Your account has been created! You are now able to log in', 'success')
        return redirect(url_for('login'))
    return render_template('register.html', title='Register', form=form)

@app.route("/login", methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            next_page = request.args.get('next')
            flash('Login successful!', 'success')
            if isinstance(next_page, str) and next_page.strip():
                url = next_page
            else:
                url = url_for('home')
            return redirect(url)
        else:
            flash('Login Unsuccessful. Please check email and password.', 'danger')
    return render_template('login.html', title='Login', form=form)

@app.route("/logout")
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('home'))

@app.route("/account")
@login_required
def account():
    orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.order_date.desc()).all()
    return render_template('account.html', title='Account', orders=orders)

@app.route('/apply_promo', methods=['POST'])
@login_required
def apply_promo():
    promo_code = request.form.get('promo_code', '').strip()
    
    if not promo_code:
        flash('Please enter a promo code.', 'danger')
        return redirect(url_for('checkout'))
    
    # Try exact match first, then try with trimmed spaces on both sides
    promotion = Promotion.query.filter_by(code=promo_code, is_active=True).first()
    if not promotion:
        # Try to find promotion with trimmed codes
        all_promotions = Promotion.query.filter_by(is_active=True).all()
        for p in all_promotions:
            if p.code.strip() == promo_code:
                promotion = p
                break
    
    if not promotion:
        flash('Invalid or inactive promo code.', 'danger')
        session.pop('applied_promo_code', None)
        return redirect(url_for('checkout'))
    
    # Check validity dates
    now = datetime.datetime.utcnow()
    if promotion.valid_from and now < promotion.valid_from:
        flash('Promotion is not yet active.', 'danger')
        session.pop('applied_promo_code', None)
        return redirect(url_for('checkout'))
    
    if promotion.valid_until and now > promotion.valid_until:
        flash('Promotion has expired.', 'danger')
        session.pop('applied_promo_code', None)
        return redirect(url_for('checkout'))
    
    # Apply the promotion
    session['applied_promo_code'] = promo_code
    cart_products, original_total_price = get_cart_details()
    discount_amount = original_total_price * (promotion.discount_percentage / 100.0)
    flash(f'Promo code "{promotion.code}" applied! You saved ${discount_amount:.2f}.', 'success')
    
    return redirect(url_for('checkout'))

@app.route('/remove_promo', methods=['POST'])
@login_required
def remove_promo():
    session.pop('applied_promo_code', None)
    flash('Promo code removed.', 'info')
    return redirect(url_for('checkout'))

@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    form = CheckoutForm()
    cart_items = session.get('cart', {})
    
    if not cart_items:
        flash('Your cart is empty.', 'info')
        return redirect(url_for('cart'))
        
    products_in_cart, original_total_price = get_cart_details()
    final_total_price = original_total_price
    applied_promotion = None
    promo_code_error = None

    # Check if there's an applied promo code in session
    if 'applied_promo_code' in session:
        promo_code = session['applied_promo_code']
        # Try exact match first, then try with trimmed spaces on both sides
        promotion = Promotion.query.filter_by(code=promo_code, is_active=True).first()
        if not promotion:
            # Try to find promotion with trimmed codes
            all_promotions = Promotion.query.filter_by(is_active=True).all()
            for p in all_promotions:
                if p.code.strip() == promo_code:
                    promotion = p
                    break
        
        if promotion:
            # Check validity dates
            now = datetime.datetime.utcnow()
            if promotion.valid_from and now < promotion.valid_from:
                promo_code_error = 'Promotion is not yet active.'
                session.pop('applied_promo_code', None)
            elif promotion.valid_until and now > promotion.valid_until:
                promo_code_error = 'Promotion has expired.'
                session.pop('applied_promo_code', None)
            else:
                discount_amount = original_total_price * (promotion.discount_percentage / 100.0)
                final_total_price = original_total_price - discount_amount
                if final_total_price < 0:
                    final_total_price = 0
                applied_promotion = promotion
                form.promo_code.data = promo_code
        else:
            session.pop('applied_promo_code', None)

    # Pre-populate form with existing user data if available
    if current_user:
        form.first_name.data = current_user.first_name if hasattr(current_user, 'first_name') and current_user.first_name else ''
        form.last_name.data = current_user.last_name if hasattr(current_user, 'last_name') and current_user.last_name else ''
        form.email.data = current_user.email
        form.phone.data = current_user.phone if hasattr(current_user, 'phone') and current_user.phone else ''
        form.address.data = current_user.address if hasattr(current_user, 'address') and current_user.address else ''
        form.city.data = current_user.city if hasattr(current_user, 'city') and current_user.city else ''
        form.state.data = current_user.state if hasattr(current_user, 'state') and current_user.state else ''
        form.zip_code.data = current_user.zip_code if hasattr(current_user, 'zip_code') and current_user.zip_code else ''
    
    # If the main checkout form was submitted to place an order
    if form.validate_on_submit():
        # Re-calculate final total to ensure it's accurate at the time of order placement
        # This prevents issues if a promo code expired between page load and submission
        temp_final_total = original_total_price
        applied_promo_at_order = None
        
        # Use the applied promo code from session for order
        if 'applied_promo_code' in session:
            promo_code = session['applied_promo_code']
            # Try exact match first, then try with trimmed spaces on both sides
            promotion = Promotion.query.filter_by(code=promo_code, is_active=True).first()
            if not promotion:
                # Try to find promotion with trimmed codes
                all_promotions = Promotion.query.filter_by(is_active=True).all()
                for p in all_promotions:
                    if p.code.strip() == promo_code:
                        promotion = p
                        break
            if promotion:
                now = datetime.datetime.utcnow()
                if not (promotion.valid_from and now < promotion.valid_from) and \
                   not (promotion.valid_until and now > promotion.valid_until):
                    discount_amount = original_total_price * (promotion.discount_percentage / 100)
                    temp_final_total = original_total_price - discount_amount
                    applied_promo_at_order = promotion

        # Create an Order
        order = Order(
            user_id=current_user.id,
            first_name=form.first_name.data,
            last_name=form.last_name.data,
            email=form.email.data,
            phone=form.phone.data,
            address=form.address.data,
            city=form.city.data,
            state=form.state.data,
            zip_code=form.zip_code.data,
            total_price=temp_final_total, # Use the potentially discounted total
            payment_method=form.payment_method.data
        )
        db.session.add(order)
        db.session.commit()

        # Create OrderItems
        for product_data in products_in_cart:
            order_item = OrderItem(
                order_id=order.id,
                product_id=product_data['product'].id,
                quantity=product_data['quantity'],
                price=product_data['product'].price # Price at time of purchase (original product price)
            )
            db.session.add(order_item)
        
        db.session.commit()
        
        session['order_id'] = order.id
        session.pop('applied_promo_code', None) # Clear promo code from session after successful order

        payment_method = form.payment_method.data
        if payment_method == 'stripe':
            # Store necessary checkout info in session for Stripe redirect
            session['checkout_form'] = {
                'first_name': form.first_name.data,
                'last_name': form.last_name.data,
                'email': form.email.data,
                'phone': form.phone.data,
                'address': form.address.data,
                'city': form.city.data,
                'state': form.state.data,
                'zip_code': form.zip_code.data,
                'payment_method': form.payment_method.data,
                'total_price': temp_final_total, # Pass the final total to Stripe
                'applied_promo_code': applied_promo_at_order.code if applied_promo_at_order else None # Store applied code
            }
            return redirect(url_for('stripe_payment'))
        elif payment_method == 'paypal':
            # Store necessary checkout info in session for PayPal redirect
            session['checkout_form'] = {
                'first_name': form.first_name.data,
                'last_name': form.last_name.data,
                'email': form.email.data,
                'phone': form.phone.data,
                'address': form.address.data,
                'city': form.city.data,
                'state': form.state.data,
                'zip_code': form.zip_code.data,
                'payment_method': form.payment_method.data,
                'total_price': temp_final_total, # Pass the final total to PayPal
                'applied_promo_code': applied_promo_at_order.code if applied_promo_at_order else None # Store applied code
            }
            return redirect(url_for('paypal_payment'))
        
        # For COD or other methods
        session.pop('cart', None)
        flash('Your order has been placed successfully!', 'success')
        return redirect(url_for('account'))

    return render_template('checkout.html', 
                           form=form, 
                           cart_products=products_in_cart, 
                           original_total_price=original_total_price,
                           final_total_price=final_total_price,
                           applied_promotion=applied_promotion,
                           promo_code_error=promo_code_error)

@app.route('/stripe_payment')
@login_required
def stripe_payment():
    form_data = session.pop('checkout_form', None)
    cart_products, total_price = get_cart_details()
    if not form_data or not cart_products:
        flash('Session expired. Please try again.', 'danger')
        return redirect(url_for('checkout'))
    # Use stored total to ensure discounts are preserved
    total_price = form_data.get('total_price', total_price)
    # Place order as paid
    order = Order(
        user_id=current_user.id,
        first_name=form_data['first_name'],
        last_name=form_data['last_name'],
        email=form_data['email'],
        phone=form_data['phone'],
        address=form_data['address'],
        city=form_data['city'],
        state=form_data['state'],
        zip_code=form_data['zip_code'],
        total_price=total_price,
        payment_method='stripe',
        payment_status='Paid'
    )
    db.session.add(order)
    db.session.commit()
    for item in cart_products:
        order_item = OrderItem(
            order_id=order.id,
            product_id=item['product'].id,
            quantity=item['quantity'],
            price=item['product'].price
        )
        db.session.add(order_item)
    db.session.commit()
    session.pop('cart', None)
    flash('Payment successful! Your order has been placed.', 'success')
    return redirect(url_for('account'))

@app.route('/paypal_payment')
def paypal_payment():
    form_data = session.get('checkout_form')
    cart_products, total_price = get_cart_details()
    if not form_data or not cart_products:
        flash('Session expired. Please try again.', 'danger')
        return redirect(url_for('checkout'))
    total_price = form_data.get('total_price', total_price)
    items = []
    for item in cart_products:
        items.append({
            "name": item['product'].name,
            "sku": str(item['product'].id),
            "price": str(item['product'].price),
            "currency": "USD",
            "quantity": item['quantity']
        })
    payment = paypalrestsdk.Payment({
        "intent": "sale",
        "payer": {"payment_method": "paypal"},
        "redirect_urls": {
            "return_url": url_for('paypal_success', _external=True),
            "cancel_url": url_for('checkout', _external=True)
        },
        "transactions": [{
            "item_list": {"items": items},
            "amount": {
                "total": str(total_price),
                "currency": "USD"
            },
            "description": "Luxe E-commerce Order"
        }]
    })
    if payment.create():
        for link in payment.links:
            if link.method == "REDIRECT":
                return redirect(link.href)
        flash('PayPal payment initiated, but no redirect link found.', 'danger') # Fallback if create() succeeds but no redirect
        return redirect(url_for('checkout'))
    else:
        flash(f'PayPal error: {payment.error}', 'danger')
        return redirect(url_for('checkout'))

@app.route('/paypal_success')
def paypal_success():
    form_data = session.pop('checkout_form', None)
    cart_products, total_price = get_cart_details()
    if not form_data or not cart_products:
        flash('Session expired. Please try again.', 'danger')
        return redirect(url_for('checkout'))
    total_price = form_data.get('total_price', total_price)
    # Place order as paid
    order = Order(
        user_id=current_user.id,
        first_name=form_data['first_name'],
        last_name=form_data['last_name'],
        email=form_data['email'],
        phone=form_data['phone'],
        address=form_data['address'],
        city=form_data['city'],
        state=form_data['state'],
        zip_code=form_data['zip_code'],
        total_price=total_price,
        payment_method='paypal',
        payment_status='Paid'
    )
    db.session.add(order)
    db.session.commit()
    for item in cart_products:
        order_item = OrderItem(
            order_id=order.id,
            product_id=item['product'].id,
            quantity=item['quantity'],
            price=item['product'].price
        )
        db.session.add(order_item)
    db.session.commit()
    session.pop('cart', None)
    flash('Payment successful! Your order has been placed.', 'success')
    return redirect(url_for('account'))

def get_cart_details():
    cart_session = session.get('cart', {})
    cart_products = []
    total_price = 0
    if cart_session:
        product_ids = [int(k) for k in cart_session.keys()]
        products = Product.query.filter(Product.id.in_(product_ids)).all()
        product_map = {str(product.id): product for product in products}
        for product_id_str, quantity in cart_session.items():
            product = product_map.get(product_id_str)
            if product:
                cart_products.append({'product': product, 'quantity': quantity})
                total_price += product.price * quantity
    return cart_products, total_price

# Function to get high-value customers
def get_high_value_customers(threshold=500):
    # Query users and their total spent
    high_value_users = db.session.query(User, db.func.sum(Order.total_price)).\
        join(Order).\
        filter(Order.user_id == User.id).\
        group_by(User.id).\
        having(db.func.sum(Order.total_price) >= threshold).\
        all()
    return high_value_users

def get_loyal_customers(min_orders=3):
    # Query users who have made a minimum number of orders
    loyal_users = db.session.query(User).\
        join(Order).\
        group_by(User.id).\
        having(db.func.count(Order.id) >= min_orders).\
        all()
    return loyal_users

# Helper function to get users in a given segment
def get_users_in_segment(segment_name):
    if segment_name == "High-Value Customers":
        return [user for user, _ in get_high_value_customers()]
    elif segment_name == "Loyal Customers":
        return get_loyal_customers()
    elif segment_name == "All Users":
        return User.query.all()
    segment = CustomerSegment.query.filter_by(name=segment_name).first()
    if segment:
        return User.query.all()
    return []

@app.route('/cart')
def cart():
    cart_products, total_price = get_cart_details()
    return render_template('cart.html', cart_products=cart_products, total_price=total_price, title='Shopping Cart')

def track_activity(activity_type, product_id=None, details=None):
    user_id = current_user.id if current_user.is_authenticated else None
    if 'session_id' not in session:
        session['session_id'] = str(uuid.uuid4())
    session_id = session['session_id']

    activity = UserActivity(
        activity_type=activity_type,
        user_id=user_id,
        session_id=session_id,
        product_id=product_id,
        details=details
    )
    db.session.add(activity)
    db.session.commit()

@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    product = Product.query.get_or_404(product_id)
    cart = session.get('cart', {})
    quantity = int(request.form.get('quantity', 1))
    cart[str(product_id)] = cart.get(str(product_id), 0) + quantity
    session['cart'] = cart
    track_activity('add_to_cart', product_id=product_id, details=f'quantity: {quantity}')
    # Clear user's recommendation cache
    if current_user.is_authenticated and recommender:
        try:
            recommender.invalidate_user_cache(str(current_user.id))
        except Exception as e:
            print(f"Cache invalidation error: {e}")
    flash('Product added to cart!', 'success')
    return redirect(request.referrer or url_for('home'))

@app.route('/remove_from_cart/<int:product_id>', methods=['POST'])
def remove_from_cart(product_id):
    cart = session.get('cart', {})
    product_id_str = str(product_id)
    if product_id_str in cart:
        del cart[product_id_str]
    session['cart'] = cart
    flash('Item removed from cart.', 'info')
    return redirect(url_for('cart'))

@app.route('/update_cart/<int:product_id>', methods=['POST'])
def update_cart(product_id):
    cart = session.get('cart', {})
    product_id_str = str(product_id)
    quantity_str = request.form.get('quantity')
    if quantity_str:
        quantity = int(quantity_str)
        if product_id_str in cart:
            if quantity > 0:
                cart[product_id_str] = quantity
            else:
                del cart[product_id_str]
        session['cart'] = cart
    return redirect(url_for('cart'))

@app.route('/api/cart/count')
def get_cart_count():
    cart_items = session.get('cart', {})
    cart_count = sum(cart_items.values())
    return jsonify({'cart_count': cart_count})

@cache.cached(timeout=60)
@app.route('/sale', defaults={'category_name': None})
@app.route('/sale/<string:category_name>')
def sale(category_name):
    query = Product.query.filter(Product.original_price.is_not(None), Product.original_price > Product.price) # type: ignore
    if category_name:
        query = query.filter(Product.category.ilike(category_name)) # type: ignore
    
    sale_products = query.all()
    categories = db.session.query(Product.category).distinct().all() # type: ignore
    categories = [c[0] for c in categories]
    return render_template('sale.html', products=sale_products, title='On Sale', categories=categories, selected_category=category_name)

@app.route('/category/<string:category_name>')
def show_category(category_name):
    display_title = category_name.capitalize()
    products_in_category = Product.query.filter(Product.category.ilike(category_name)).all() # type: ignore
    return render_template('category_page.html', title=display_title, products=products_in_category, category_name=category_name)

@app.route('/login/github')
def github_login():
    redirect_uri = url_for('github_auth', _external=True)
    if github:
        return github.authorize_redirect(redirect_uri) # type: ignore
    else:
        flash('GitHub OAuth not configured.', 'danger')
        return redirect(url_for('login'))

@app.route('/github/auth')
def github_auth():
    if not github:
        flash('GitHub OAuth not configured.', 'danger')
        return redirect(url_for('login'))
    token = github.authorize_access_token() # type: ignore
    user_info = github.get('user').json() # type: ignore
    email = user_info.get('email')
    name = user_info.get('name') or user_info.get('login')

    if not email:
        flash('GitHub email not public. Please make your email public on GitHub or use a different login method.', 'danger')
        return redirect(url_for('login'))

    user = User.query.filter_by(email=email).first()
    if not user:
        existing_user_by_name = User.query.filter_by(username=name).first()
        if existing_user_by_name:
            name = f"{name}_{os.urandom(4).hex()}"
        user = User(username=name, email=email)
        user.set_password(os.urandom(16).hex())
        db.session.add(user)
        db.session.commit()
        flash('Your account has been created via GitHub!', 'success')
    
    login_user(user)
    flash('Successfully logged in with GitHub.', 'success')
    return redirect(url_for('home')) # type: ignore

@app.route('/login/facebook')
def facebook_login():
    redirect_uri = url_for('facebook_auth', _external=True)
    if facebook:
        return facebook.authorize_redirect(redirect_uri) # type: ignore
    else:
        flash('Facebook OAuth not configured.', 'danger')
        return redirect(url_for('login'))

@app.route('/facebook/auth')
def facebook_auth():
    if not facebook:
        flash('Facebook OAuth not configured.', 'danger')
        return redirect(url_for('login'))
    token = facebook.authorize_access_token() # type: ignore
    user_info = facebook.get('me?fields=id,name,email').json() # type: ignore
    email = user_info.get('email')
    name = user_info.get('name')

    if not email:
        flash('Facebook email permission not granted or email not available. Please try a different login method.', 'danger')
        return redirect(url_for('login'))

    user = User.query.filter_by(email=email).first()
    if not user:
        existing_user_by_name = User.query.filter_by(username=name).first()
        if existing_user_by_name:
            name = f"{name}_{os.urandom(4).hex()}"
        user = User(username=name, email=email)
        user.set_password(os.urandom(16).hex())
        db.session.add(user)
        db.session.commit()
        flash('Your account has been created via Facebook!', 'success')
    
    login_user(user)
    flash('Successfully logged in with Facebook.', 'success')
    return redirect(url_for('home')) # type: ignore

def add_sample_products():
    if not Product.query.first():
        product_data = [
            {"name": 'G-Shock Casioak', "description": 'Sleek and modern G-Shock with distinctive octagonal bezel design.', "price": 199.99, "image_url1": 'Watches/Flux_Dev_A_sleek_and_sophisticated_black_watch_bathed_in_cinem_0.jpg', "category": 'watches'},
            {"name": 'G-Shock Bluetooth', "description": 'Advanced G-Shock with Bluetooth connectivity.', "price": 249.99, "image_url1": 'Watches/g-shock2.png', "category": 'watches'},
            {"name": 'G-Shock Digital 5000', "description": 'Classic digital G-Shock with modern features.', "price": 179.99, "image_url1": 'Watches/g-shock.png', "category": 'watches'},
            {"name": 'G-Shock GA710', "description": 'Bold and rugged G-Shock design.', "price": 159.99, "original_price": 199.99, "image_url1": 'Watches/3333.png', "category": 'watches'},
            {"name": 'Citizen Blue Chronograph', "description": 'Elegant blue dial chronograph watch.', "price": 299.99, "original_price": 399.99, "image_url1": 'Watches/citizen_blue_chronograph_pakistan.webp', "category": 'watches'},
            {"name": 'Citizen Eco-Drive', "description": 'Solar-powered chronograph with precision timing.', "price": 399.99, "image_url1": 'Watches/citizen_ecodrive_chronograph_cb5894.jpg', "category": 'watches'},
            {"name": 'Citizen Skyhawk', "description": "Professional pilot's watch with analog-digital display.", "price": 549.99, "image_url1": 'Watches/citizen_skyhawk_analog_digital_pakistan.jpg', "category": 'watches'},
            {"name": 'Jaeger-LeCoultre Ultra Thin', "description": 'Luxurious ultra-thin masterpiece.', "price": 99.99, "original_price": 999.9, "image_url1": 'Watches/jaeger_lecoultre_master_ultra_thin.jpg', "category": 'watches'},
            {"name": 'Jaeger-LeCoultre Reverso', "description": 'Iconic reversible case luxury watch.', "price": 8999.99, "image_url1": 'Watches/jaeger_lecoultre_reverso_classic.webp', "category": 'watches'},
            {"name": "L'Oreal Infallible Foundation", "description": 'Long-lasting fresh wear foundation.', "price": 15.99, "image_url1": 'Cosmetics/loreal_infallible_fresh_wear_foundation.png', "category": 'cosmetics'},
            {"name": "L'Oreal Pakistan Set", "description": 'Complete makeup collection set.', "price": 49.99, "image_url1": 'Cosmetics/loreal_pakistan_makeup_set.jpg', "category": 'cosmetics'},
            {"name": "L'Oreal Voluminous Mascara", "description": 'Volume-building black mascara.', "price": 9.99, "image_url1": 'Cosmetics/loreal_voluminous_mascara.jpg', "category": 'cosmetics'},
            {"name": 'MAC Hyper Real Foundation', "description": 'Skin-perfecting serum foundation.', "price": 42.00, "image_url1": 'Cosmetics/mac_hyper_real_serumizer_foundation.jpg', "category": 'cosmetics'},
            {"name": 'MAC Look in a Box', "description": 'Complete makeup collection.', "price": 89.99, "image_url1": 'Cosmetics/mac_look_in_a_box_collection.png', "category": 'cosmetics'},
            {"name": 'Maybelline 4-in-1 Perfector', "description": 'All-in-one glow perfector.', "price": 12.99, "original_price": 15.99, "image_url1": 'Cosmetics/maybelline_4in1_perfector_glow.png', "category": 'cosmetics'},
            {"name": 'Maybelline Fit Me Concealer', "description": 'Skin-matching concealer.', "price": 8.99, "image_url1": 'Cosmetics/maybelline_fit_me_concealer_pakistan.jpg', "category": 'cosmetics'},
            {"name": 'Maybelline Foundation Set', "description": 'Complete foundation and concealer collection.', "price": 29.99, "image_url1": 'Cosmetics/maybelline_foundation_concealer_collection.jpg', "category": 'cosmetics'},
            {"name": 'Revlon Colorstay Eyeliner', "description": 'Long-lasting precision eyeliner.', "price": 7.99, "image_url1": 'Cosmetics/revlon_colorstay_eyeliner.jpg', "category": 'cosmetics'},
            {"name": 'Chanel Coco Mademoiselle', "description": 'Elegant and sophisticated fragrance.', "price": 135.00, "image_url1": 'Perfumes/Chanel_COCO.png', "category": 'perfume'},
            {"name": 'Dior Sauvage Parfum', "description": 'Bold and mysterious masculine scent.', "price": 120.00, "image_url1": 'Perfumes/dior_sauvage_parfum.webp', "category": 'perfume'},
            {"name": "Hugo Boss Bottled Infinite", "description": "Modern and refined gentleman's fragrance.", "price": 85.00, "original_price": 110.00, "image_url1": 'Perfumes/HUGO_BOSS.png', "category": 'perfume'},
            {"name": 'Jimmy Choo EDP', "description": 'Luxurious feminine fragrance.', "price": 89.99, "image_url1": 'Perfumes/jimmy_choo_edp_pakistan.jpg', "category": 'perfume'},
            {"name": 'Jimmy Choo Fever', "description": "Intense and captivating women's fragrance.", "price": 95.00, "image_url1": 'Perfumes/jimmy_choo_fever.jpg', "category": 'perfume'},
            {"name": 'Jimmy Choo Man Aqua', "description": 'Fresh and aquatic masculine scent.', "price": 75.00, "image_url1": 'Perfumes/jimmy_aqua.png', "category": 'perfume'},
            {"name": 'Jimmy Choo Man Extreme', "description": 'Bold and intense masculine fragrance.', "price": 99.99, "image_url1": 'Perfumes/jimmy_choo_man_extreme_edp.jpg', "category": 'perfume'},
            {"name": 'Jo Malone Lime Basil', "description": 'Fresh citrus and herbal cologne.', "price": 142.00, "image_url1": 'Perfumes/jo_malone_lime_basil_mandarin.png', "category": 'perfume'},
            {"name": 'Jo Malone Wood Sage', "description": 'Natural and earthy unisex fragrance.', "price": 142.00, "image_url1": 'Perfumes/jo_malone_wood_sage_sea_salt.png', "category": 'perfume'},
            {"name": 'Miss Dior', "description": 'Timeless feminine floral fragrance.', "price": 112.00, "image_url1": 'Perfumes/miss_dior_eau_de_parfum.jpg', "category": 'perfume'}
        ] # type: ignore
        for data in product_data:
            data['stock'] = 10
        sample_products = [Product(**data) for data in product_data]
        db.session.bulk_save_objects(sample_products)
        db.session.commit()
        print("Added sample products to the database.") # type: ignore

@app.route('/search')
def search():
    query = request.args.get('q', '')
    page = request.args.get('page', 1, type=int)
    if query:
        track_activity('search', details=query)
    
    # Use ilike for case-insensitive search and handle pagination correctly
    products_pagination = Product.query.filter(Product.name.ilike(f'%{query}%')).paginate(page=page, per_page=12, error_out=False)

    return render_template('search_results.html', products=products_pagination, query=query)

@app.route('/api/search')
def api_search():
    query = request.args.get('q', '').strip()
    products = []
    if query:
        products = Product.query.filter(
            (Product.name.ilike(f'%{query}%')) | (Product.description.ilike(f'%{query}%')) # type: ignore
        ).limit(8).all()
    return {
        'products': [
            {
                'id': p.id,
                'name': p.name,
                'image_url': p.image_url1,
                'category': p.category,
                'url': url_for('product_detail', product_id=p.id)
            } for p in products
        ]
    }

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    error = None
    if request.method == 'POST':
        password = request.form.get('password', '')
        if password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            return redirect(url_for('admin_dashboard'))
        else:
            error = 'Invalid password.'
    return render_template('admin_login.html', error=error)

@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    return redirect(url_for('admin_login'))

@app.route('/admin/dashboard')
@admin_login_required
def admin_dashboard():
    page = request.args.get('page', 1, type=int)
    per_page = 10
    total_users = User.query.count()
    total_products = Product.query.count()
    total_orders = Order.query.count()
    has_activity_data = UserActivity.query.first() is not None
    all_products = Product.query.order_by(Product.id.desc()).paginate(page=page, per_page=per_page, error_out=False)
    return render_template('admin_dashboard.html', 
                           total_users=total_users, 
                           total_products=total_products, 
                           total_orders=total_orders, 
                           has_activity_data=has_activity_data,
                           all_products=all_products)

@app.route('/admin/high_value_customers')
@admin_login_required
def admin_high_value_customers():
    high_value_customers = get_high_value_customers()
    return render_template('admin_high_value_customers.html', high_value_customers=high_value_customers, title='High-Value Customers')

@app.route('/admin/analytics')
@admin_login_required
def admin_analytics():
    page = request.args.get('page', 1, type=int)

    # Recent activities with pagination
    recent_activities = UserActivity.query.order_by(desc(UserActivity.timestamp)).paginate(page=page, per_page=20, error_out=False)

    # Activity counts
    activity_counts = dict(db.session.query(
        UserActivity.activity_type, func.count(UserActivity.activity_type)
    ).group_by(UserActivity.activity_type).all())

    # Top viewed products
    top_products = db.session.query(
        Product, func.count(UserActivity.product_id).label('view_count')
    ).join(UserActivity, Product.id == UserActivity.product_id)\
    .filter(UserActivity.activity_type == 'view_product')\
    .group_by(Product.id).order_by(desc('view_count')).limit(5).all()

    # Top search terms
    top_searches = db.session.query(
        UserActivity.details, func.count(UserActivity.details).label('search_count')
    ).filter(UserActivity.activity_type == 'search')\
    .group_by(UserActivity.details).order_by(desc('search_count')).limit(5).all()

    # High-Value Customers (already present, but for passing to template)
    high_value_customers_list = get_high_value_customers()
    high_value_customer_count = len(high_value_customers_list)

    # New Customers (e.g., registered in last 7 days)
    seven_days_ago = datetime.datetime.utcnow() - datetime.timedelta(days=7)
    new_customers_count = User.query.filter(User.id > 0, User.id.in_([u.id for u in User.query.filter(User.id > 0).all()])).count() - User.query.filter(User.id > 0, User.activities.any(UserActivity.timestamp < seven_days_ago)).count()
    if new_customers_count < 0:
        new_customers_count = 0
    new_customer_segment = CustomerSegment.query.filter_by(name="New Customers").first()
    if not new_customer_segment:
        new_customer_segment = CustomerSegment(name="New Customers", description="Users registered in the last 7 days who haven't had prior activity.")
        db.session.add(new_customer_segment)
        db.session.commit()

    # All Users (for display, a general segment)
    all_users_count = User.query.count()
    all_users_segment = CustomerSegment.query.filter_by(name="All Users").first()
    if not all_users_segment:
        all_users_segment = CustomerSegment(name="All Users", description="All registered users.")
        db.session.add(all_users_segment)
        db.session.commit()


    return render_template('admin_analytics.html',
                           recent_activities=recent_activities,
                           activity_counts=activity_counts,
                           top_products=top_products,
                           top_searches=top_searches,
                           high_value_customers=high_value_customers_list, # Pass the list for detailed display
                           high_value_customer_count=high_value_customer_count, # Pass count for summary
                           new_customers_count=new_customers_count, # Pass count for summary
                           all_users_count=all_users_count # Pass count for summary
                           )

@app.route('/admin/add_product', methods=['GET', 'POST'])
@admin_login_required
def add_product():
    form = ProductForm()
    # Map category value to static folder name
    category_folder_map = {
        'watches': 'Watches',
        'cosmetics': 'Cosmetics',
        'perfume': 'Perfumes',
        'home': 'Home',
    }
    if form.validate_on_submit():
        category_folder = category_folder_map.get(form.category.data, form.category.data)
        
        product = Product()
        product.name=form.name.data
        product.description=form.description.data
        product.price=form.price.data
        product.original_price=form.original_price.data if form.original_price.data else None
        product.category=form.category.data
        product.stock=form.stock.data

        for i in range(1, 7):
            field_name = f'image_url{i}'
            image_filename = getattr(form, field_name).data
            if image_filename:
                image_filename_only = os.path.basename(image_filename)
                setattr(product, field_name, f"{category_folder}/{image_filename_only}")
            else:
                setattr(product, field_name, None)

        db.session.add(product)
        db.session.commit()
        flash('Product added successfully!', 'success')
        return redirect(url_for('admin_dashboard'))
    return render_template('admin_add_product.html', form=form, title='Add Product')

@app.route('/admin/segments')
@admin_login_required
def admin_segments():
    segments = CustomerSegment.query.all()
    return render_template('admin_segments.html', segments=segments, title='Manage Customer Segments')

@app.route('/admin/segments/add', methods=['GET', 'POST'])
@admin_login_required
def admin_add_segment():
    form = CustomerSegmentForm()
    if form.validate_on_submit():
        segment = CustomerSegment(name=form.name.data, description=form.description.data)
        db.session.add(segment)
        db.session.commit()
        flash('Customer segment added successfully!', 'success')
        return redirect(url_for('admin_segments'))
    return render_template('admin_add_segment.html', form=form, title='Add Customer Segment')

@app.route('/admin/segments/<int:segment_id>/edit', methods=['GET', 'POST'])
@admin_login_required
def admin_edit_segment(segment_id):
    segment = CustomerSegment.query.get_or_404(segment_id)
    form = CustomerSegmentForm(obj=segment)
    if form.validate_on_submit():
        form.populate_obj(segment)
        db.session.commit()
        flash('Customer segment updated successfully!', 'success')
        return redirect(url_for('admin_segments'))
    return render_template('admin_edit_segment.html', form=form, title='Edit Customer Segment')

@app.route('/admin/segments/<int:segment_id>/delete', methods=['POST'])
@admin_login_required
def admin_delete_segment(segment_id):
    segment = CustomerSegment.query.get_or_404(segment_id)
    db.session.delete(segment)
    db.session.commit()
    flash('Customer segment deleted successfully!', 'info')
    return redirect(url_for('admin_segments'))

@app.route('/admin/promotions')
@admin_login_required
def admin_promotions():
    promotions = Promotion.query.all()
    return render_template('admin_promotions.html', promotions=promotions, title='Manage Promotions')


# --- ADMIN SEND TARGETED PROMOTION ---

# --- FORM FOR ADMIN SEND TARGETED PROMOTION ---
class AdminSendTargetedPromotionForm(FlaskForm):
    segment = SelectField('Customer Segment', choices=[], validators=[DataRequired()])
    promotion = SelectField('Promotion', choices=[], validators=[DataRequired()])
    submit = SubmitField('Send Promotion')

# REMOVED DUPLICATE ROUTE - See line 2030 for the actual implementation
# @app.route('/admin/send_targeted_promotion', methods=['GET', 'POST'])
# @admin_login_required
# def admin_send_targeted_promotion():
#     # Populate form with available segments and promotions
#     form = AdminSendTargetedPromotionForm()
#     form.segment.choices = [(s.id, s.name) for s in CustomerSegment.query.all()]
#     form.promotion.choices = [(p.id, p.name) for p in Promotion.query.all()]
#     if form.validate_on_submit():
#         # Placeholder: implement actual sending logic here
#         flash('Targeted promotion sent (placeholder).', 'success')
#         return redirect(url_for('admin_dashboard'))
#     return render_template('admin_send_targeted_promotion.html', title='Send Targeted Promotion', form=form)


# Fix: Properly register the add promotion route at the top level
@app.route('/admin/promotions/add', methods=['GET', 'POST'])
@admin_login_required
def admin_add_promotion():
    form = PromotionForm()
    if form.validate_on_submit():
        valid_from = None
        if form.valid_from.data and form.valid_from.data.strip():
            try:
                valid_from = datetime.datetime.strptime(form.valid_from.data, '%Y-%m-%d')
            except ValueError:
                flash('Invalid date format for Valid From. Please use YYYY-MM-DD format.', 'danger')
                return render_template('admin_add_promotion.html', form=form, title='Add Promotion')
        valid_until = None
        if form.valid_until.data and form.valid_until.data.strip():
            try:
                valid_until = datetime.datetime.strptime(form.valid_until.data, '%Y-%m-%d')
            except ValueError:
                flash('Invalid date format for Valid Until. Please use YYYY-MM-DD format.', 'danger')
                return render_template('admin_add_promotion.html', form=form, title='Add Promotion')
        promotion = Promotion(
            name=form.name.data,
            code=form.code.data,
            discount_percentage=form.discount_percentage.data,
            valid_from=valid_from,
            valid_until=valid_until,
            is_active=form.is_active.data
        )
        db.session.add(promotion)
        db.session.commit()
        flash('Promotion added successfully!', 'success')
        return redirect(url_for('admin_promotions'))
    return render_template('admin_add_promotion.html', form=form, title='Add Promotion')

@app.route('/admin/promotions/<int:promotion_id>/edit', methods=['GET', 'POST'])
@admin_login_required
def admin_edit_promotion(promotion_id):
    promotion = Promotion.query.get_or_404(promotion_id)
    form = PromotionForm(obj=promotion)
    if form.validate_on_submit():
        # Manually process dates to handle optional and formatting
        promotion.name = form.name.data
        promotion.code = form.code.data
        promotion.discount_percentage = form.discount_percentage.data
        promotion.is_active = form.is_active.data

        # Handle valid_from (optional)
        if form.valid_from.data and form.valid_from.data.strip():
            try:
                promotion.valid_from = datetime.datetime.strptime(form.valid_from.data, '%Y-%m-%d')
            except ValueError:
                flash('Invalid date format for Valid From. Please use YYYY-MM-DD format.', 'danger')
                return render_template('admin_edit_promotion.html', form=form, title='Edit Promotion')
        else:
            promotion.valid_from = None
        
        # Handle valid_until (optional)
        if form.valid_until.data and form.valid_until.data.strip():
            try:
                promotion.valid_until = datetime.datetime.strptime(form.valid_until.data, '%Y-%m-%d')
            except ValueError:
                flash('Invalid date format for Valid Until. Please use YYYY-MM-DD format.', 'danger')
                return render_template('admin_edit_promotion.html', form=form, title='Edit Promotion')
        else:
            promotion.valid_until = None

        db.session.commit()
        flash('Promotion updated successfully!', 'success')
        return redirect(url_for('admin_promotions'))
    # Pre-populate form fields for GET request
    form.valid_from.data = promotion.valid_from.strftime('%Y-%m-%d') if promotion.valid_from else ''
    form.valid_until.data = promotion.valid_until.strftime('%Y-%m-%d') if promotion.valid_until else ''
    return render_template('admin_edit_promotion.html', form=form, title='Edit Promotion')

@app.route('/admin/promotions/<int:promotion_id>/delete', methods=['POST'])
@admin_login_required
def admin_delete_promotion(promotion_id):
    promotion = Promotion.query.get_or_404(promotion_id)
    db.session.delete(promotion)
    db.session.commit()
    flash('Promotion deleted successfully!', 'info')
    return redirect(url_for('admin_promotions'))

@app.route('/admin/product/<int:product_id>/edit', methods=['GET', 'POST'])
@admin_login_required
def admin_edit_product(product_id):
    product = Product.query.get_or_404(product_id)
    form = ProductForm(obj=product)
    category_folder_map = {
        'watches': 'Watches',
        'cosmetics': 'Cosmetics',
        'perfume': 'Perfumes',
        'home': 'Home',
    }
    if form.validate_on_submit():
        category_folder = category_folder_map.get(form.category.data, form.category.data)
        for i in range(1, 7):
            image_field = getattr(form, f'image_url{i}')
            if image_field.data:
                image_filename_only = os.path.basename(image_field.data)
                image_field.data = f"{category_folder}/{image_filename_only}"
        form.populate_obj(product)
        db.session.commit()
        flash('Product updated successfully!', 'success')
        return redirect(url_for('admin_dashboard'))
    original_image_urls = {i: getattr(product, f'image_url{i}') or '' for i in range(1, 7)}
    return render_template('admin_edit_product.html', form=form, product=product, title='Edit Product', original_image_urls=original_image_urls)

@app.route('/admin/product/<int:product_id>/delete', methods=['POST'])
@admin_login_required
def admin_delete_product(product_id):
    product = Product.query.get_or_404(product_id)
    db.session.delete(product)
    db.session.commit()
    flash('Product deleted successfully!', 'info')
    return redirect(url_for('admin_dashboard'))

@app.route('/api/generate_description', methods=['POST'])
@admin_login_required
def api_generate_description() -> Any:
    data = request.get_json()
    if not data:
        return jsonify({'error': 'Invalid request format. JSON expected.'}), 400
    product_name = data.get('product_name')
    category = data.get('category')
    image_filename = data.get('image_filename')
    if not product_name or not category:
        return jsonify({'error': 'Product name and category are required.'}), 400
    
    # Add a random seed, timestamp, and creative instruction to the prompt for more variety
    creative_seed = random.randint(1000, 9999)
    timestamp = datetime.datetime.now().isoformat()
    creative_instruction = random.choice([
        "Make it sound like a limited-edition luxury item.",
        "Use evocative, sensory language.",
        "Highlight exclusivity and craftsmanship.",
        "Appeal to the senses and lifestyle.",
        "Emphasize elegance and sophistication."
    ])
    prompt = (
        "You are a world-class e-commerce copywriter for a luxury brand.\n"
        "Based on the provided product image and details, write a captivating, concise, and luxurious-sounding product description. "
        "The description must be direct, ready to be pasted on a website, and should be no more than two sentences. "
        "Do not provide options, suggestions, or conversational text. Provide only the final description text itself.\n\n"
        f"Product Name: {product_name}\n"
        f"Category: {category}\n"
        f"Creative Seed: {creative_seed}\n"
        f"Timestamp: {timestamp}\n"
        f"Creative Instruction: {creative_instruction}"
    )

    description = generate_seo_description(
        product_name=product_name, 
        prompt_template=prompt, 
        image_filename=image_filename, 
        category=category
    )

    if description and "Gemini API key not configured" not in description:
        return jsonify({'description': description.strip()})
    elif "Gemini API key not configured" in (description or ""):
        return jsonify({'error': description}), 500
    else:
        return jsonify({'error': 'Failed to generate description from Gemini API.'}), 500

GEMINI_API_URL = 'https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent'

def generate_seo_description(product_name, prompt_template=None, image_filename=None, category=None):
    if not GEMINI_API_KEY:
        print("ERROR: GEMINI_API_KEY is not configured.")
        return "Gemini API key not configured. Please contact the administrator."
    
    parts = []
    prompt = prompt_template if prompt_template else (
        f"Write a unique, SEO-friendly product description for: {product_name} in category {category}. "
        "Make it luxurious, engaging, and concise (1-2 sentences)."
        )
    parts.append({"text": prompt})

    image_warning = None
    if image_filename:
        image_path = os.path.join(basedir, 'static', image_filename.replace('/', os.sep).replace('\\', os.sep))
        if os.path.exists(image_path):
            try:
                mime_type, _ = mimetypes.guess_type(image_path)
                if mime_type:
                    with open(image_path, "rb") as image_file:
                        encoded_string = base64.b64encode(image_file.read()).decode('utf-8')
                        parts.append({
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": encoded_string
                            }
                        })
                else:
                    print(f"Warning: Could not determine MIME type for {image_path}")
            except Exception as e:
                print(f"Error encoding image {image_path}: {e}")
        else:
            image_warning = f"[Warning: Image file not found at {image_path}]"
            print(image_warning)

    headers = {"Content-Type": "application/json"}
    data = {
        "contents": [{"parts": parts}]
    }
    params = {"key": GEMINI_API_KEY}
    try:
        response = requests.post(GEMINI_API_URL, headers=headers, params=params, json=data, timeout=20)
        print(f"Gemini API response: {response.text}")
        response.raise_for_status()
        desc = response.json()['candidates'][0]['content']['parts'][0]['text']
        if image_warning:
            desc = image_warning + "\n" + desc
        return desc
    except Exception as e:
        print(f"Gemini API error: {e}")
        return None

SERP_API_URL = 'https://serpapi.com/search.json'

def fetch_related_keywords(query):
    try:
        params = {
            'q': query,
            'api_key': SERP_API_KEY,
            'engine': 'google',
            'google_domain': 'google.com',
            'gl': 'us',
            'hl': 'en',
        }
        response = requests.get(SERP_API_URL, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        keywords = set()
        # Get related searches
        if 'related_searches' in data:
            for item in data['related_searches']:
                if 'query' in item:
                    keywords.add(item['query'])
        # Get "People also ask"
        if 'related_questions' in data:
            for item in data['related_questions']:
                if 'question' in item:
                    keywords.add(item['question'])
        # Get organic results titles
        if 'organic_results' in data:
            for item in data['organic_results']:
                if 'title' in item:
                    keywords.add(item['title'])
        return list(keywords)
    except Exception as e:
        print(f"SERP API error: {e}")
        return []

# Ping Google and Bing after SEO update
import threading

def ping_search_engines():
    sitemap_url = url_for('sitemap', _external=True)
    try:
        google_ping = f'https://www.google.com/ping?sitemap={sitemap_url}'
        bing_ping = f'https://www.bing.com/ping?sitemap={sitemap_url}'
        requests.get(google_ping, timeout=5)
        requests.get(bing_ping, timeout=5)
        print('Pinged Google and Bing with sitemap.')
    except Exception as e:
        print(f'Error pinging search engines: {e}')

# SEO Analytics and Monitoring
def analyze_seo_performance():
    """Analyze SEO performance of products"""
    with app.app_context():
        products = Product.query.all()
        seo_report = {
            'total_products': len(products),
            'products_with_meta_title': 0,
            'products_with_meta_description': 0,
            'products_with_alt_text': 0,
            'products_with_description': 0,
            'avg_title_length': 0,
            'avg_desc_length': 0,
            'issues': []
        }
        
        title_lengths = []
        desc_lengths = []
        
        for product in products:
            # Check completeness
            if product.meta_title:
                seo_report['products_with_meta_title'] += 1
                title_lengths.append(len(product.meta_title))
                if len(product.meta_title) > 60:
                    seo_report['issues'].append(f"Product {product.id}: Title too long ({len(product.meta_title)} chars)")
            
            if product.meta_description:
                seo_report['products_with_meta_description'] += 1
                desc_lengths.append(len(product.meta_description))
                if len(product.meta_description) > 160:
                    seo_report['issues'].append(f"Product {product.id}: Description too long ({len(product.meta_description)} chars)")
            
            if product.image_alt_text:
                seo_report['products_with_alt_text'] += 1
            
            if product.description and len(product.description) > 40:
                seo_report['products_with_description'] += 1
        
        # Calculate averages
        if title_lengths:
            seo_report['avg_title_length'] = sum(title_lengths) / len(title_lengths)
        if desc_lengths:
            seo_report['avg_desc_length'] = sum(desc_lengths) / len(desc_lengths)
        
        return seo_report

@app.route('/admin/seo_analytics')
@admin_login_required
def seo_analytics():
    """Display SEO analytics dashboard"""
    report = analyze_seo_performance()
    return render_template('admin_seo_analytics.html', report=report)

def check_duplicate_content():
    """Check for duplicate meta titles and descriptions"""
    products = Product.query.all()
    title_counts = {}
    desc_counts = {}
    
    for product in products:
        if product.meta_title:
            title_counts[product.meta_title] = title_counts.get(product.meta_title, 0) + 1
        if product.meta_description:
            desc_counts[product.meta_description] = desc_counts.get(product.meta_description, 0) + 1
    
    duplicates = {
        'titles': {title: count for title, count in title_counts.items() if count > 1},
        'descriptions': {desc: count for desc, count in desc_counts.items() if count > 1}
    }
    
    return duplicates

# Update SEO worker to ping search engines after running
# --- Updated SEO Background Worker ---
def seo_background_worker():
    with app.app_context():
        products = Product.query.all()
        for product in products:
            # Fetch related keywords for this product
            keywords = fetch_related_keywords(f"{product.name} {product.category}")
            keywords_str = ', '.join(keywords[:5]) if keywords else ''

            # --- Product Description ---
            if not product.description or len(product.description) < 40:
                prompt = (
                    "You are a world-class e-commerce copywriter for a luxury brand.\n"
                    "Based on the provided product image and details, write a captivating, concise, and luxurious-sounding product description. "
                    "The description must be direct, ready to be pasted on a website, and should be no more than two sentences. "
                    "Do not provide options, suggestions, or conversational text. Provide only the final description text itself.\n\n"
                    f"Product Name: {product.name}\n"
                    f"Category: {product.category}\n"
                    f"Target Keywords: {keywords_str}"
                )
                new_desc = generate_seo_description(product.name, prompt_template=prompt, image_filename=product.image_url1, category=product.category)
                if new_desc and "Gemini API key not configured" not in new_desc:
                    product.description = new_desc.strip()
                    print(f"Updated SEO description for: {product.name}")

            # --- Meta Title ---
            if not product.meta_title or len(product.meta_title) < 10:
                meta_title_prompt = (
                    "Write a short, SEO-optimized meta title for this product. Include the main keyword(s) and keep it under 60 characters.\n"
                    f"Product Name: {product.name}\n"
                    f"Category: {product.category}\n"
                    f"Target Keywords: {keywords_str}"
                )
                meta_title = generate_seo_description(product.name, prompt_template=meta_title_prompt, image_filename=None, category=product.category)
                if meta_title:
                    product.meta_title = meta_title.strip()[:180]
                    print(f"Updated meta title for: {product.name}")

            # --- Meta Description ---
            if not product.meta_description or len(product.meta_description) < 40:
                meta_desc_prompt = (
                    "Write a compelling, SEO-optimized meta description for this product. Include the main keyword(s) and keep it under 160 characters.\n"
                    f"Product Name: {product.name}\n"
                    f"Category: {product.category}\n"
                    f"Target Keywords: {keywords_str}"
                )
                meta_desc = generate_seo_description(product.name, prompt_template=meta_desc_prompt, image_filename=None, category=product.category)
                if meta_desc:
                    product.meta_description = meta_desc.strip()[:255]
                    print(f"Updated meta description for: {product.name}")

            # --- Image Alt Text ---
            if not product.image_alt_text or len(product.image_alt_text) < 10:
                alt_prompt = (
                    "Write a descriptive, SEO-friendly alt text for this product image. Include the main keyword(s) and keep it under 100 characters.\n"
                    f"Product Name: {product.name}\n"
                    f"Category: {product.category}\n"
                    f"Target Keywords: {keywords_str}"
                )
                alt_text = generate_seo_description(product.name, prompt_template=alt_prompt, image_filename=product.image_url1, category=product.category)
                if alt_text:
                    # Sanitize: Only use the first line, remove markdown, limit length
                    clean_alt = alt_text.split('\n')[0].split('**')[-1].split('`')[-1].strip()
                    # Remove any leading emoji or non-alphanumeric
                    import re
                    clean_alt = re.sub(r'^[^\w\d]+', '', clean_alt)
                    # Fallback if still too long or empty
                    if not clean_alt or len(clean_alt) > 120:
                        clean_alt = f"{product.name} - {product.category}"
                    product.image_alt_text = clean_alt[:120]
                    print(f"Updated image alt text for: {product.name}")

            db.session.commit()
            print(f"Checked product: {product.name}")
        print("SEO background job completed.")
        # Ping search engines in a background thread
        threading.Thread(target=ping_search_engines, daemon=True).start()

@app.route('/product/<int:product_id>', methods=['GET', 'POST'])
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    track_activity('view_product', product_id=product.id)
    form = ReviewForm()
    if form.validate_on_submit():
        if not current_user.is_authenticated:
            flash('You must be logged in to submit a review.', 'info')
            return redirect(url_for('login'))
        
        rating_value = form.rating.data
        if rating_value is None:
            flash('Rating is required.', 'danger')
            return redirect(url_for('product_detail', product_id=product_id))

        review = Review(
            user_id=current_user.id,
            product_id=product_id,
            rating=int(rating_value),
            text=form.text.data
        )
        db.session.add(review)
        db.session.commit()
        flash('Your review has been submitted!', 'success')
        return redirect(url_for('product_detail', product_id=product_id))

    reviews = Review.query.filter_by(product_id=product.id).order_by(Review.timestamp.desc()).all()
    return render_template('product_detail.html', product=product, form=form, reviews=reviews)

@app.route('/new')
def new_arrivals():
    products = Product.query.order_by(Product.id.desc()).limit(12).all()
    return render_template('new_arrivals.html', products=products, title='New Arrivals')

@app.route('/wishlist')
@login_required
def wishlist():
    wishlist_items = Wishlist.query.filter_by(user_id=current_user.id).all()
    products = [item.product for item in wishlist_items]
    return render_template('wishlist.html', products=products, title='My Wishlist')

@app.route('/wishlist/add/<int:product_id>', methods=['POST'])
@login_required
def add_to_wishlist(product_id):
    existing = Wishlist.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    if not existing:
        wishlist_item = Wishlist(user_id=current_user.id, product_id=product_id)
        db.session.add(wishlist_item)
        db.session.commit()
        # Clear recommendation cache for user
        if recommender:
            try:
                recommender.invalidate_user_cache(str(current_user.id))
            except Exception as e:
                print(f"Cache invalidation error: {e}")
        flash('Added to your wishlist!', 'success')
    else:
        flash('This product is already in your wishlist.', 'info')
    url = str(request.referrer) if request.referrer else url_for('wishlist')
    return redirect(url)

@app.route('/wishlist/remove/<int:product_id>', methods=['POST'])
@login_required
def remove_from_wishlist(product_id):
    item = Wishlist.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    if item:
        db.session.delete(item)
        db.session.commit()
        flash('Removed from your wishlist.', 'info')
    url = str(request.referrer) if request.referrer else url_for('wishlist')
    return redirect(url)

@app.route('/sitemap.xml')
def sitemap():
    products = Product.query.all()
    urlset = ET.Element('urlset', xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    # Home
    url = ET.SubElement(urlset, 'url')
    ET.SubElement(url, 'loc').text = url_for('home', _external=True)
    ET.SubElement(url, 'lastmod').text = datetime.datetime.utcnow().date().isoformat()
    ET.SubElement(url, 'changefreq').text = 'daily'
    ET.SubElement(url, 'priority').text = '1.0'
    # Product pages
    for product in products:
        url = ET.SubElement(urlset, 'url')
        ET.SubElement(url, 'loc').text = url_for('product_detail', product_id=product.id, _external=True)
        ET.SubElement(url, 'lastmod').text = datetime.datetime.utcnow().date().isoformat()
        ET.SubElement(url, 'changefreq').text = 'weekly'
        ET.SubElement(url, 'priority').text = '0.8'
    # Category pages
    categories = set(p.category for p in products)
    for cat in categories:
        url = ET.SubElement(urlset, 'url')
        ET.SubElement(url, 'loc').text = url_for('show_category', category_name=cat, _external=True)
        ET.SubElement(url, 'lastmod').text = datetime.datetime.utcnow().date().isoformat()
        ET.SubElement(url, 'changefreq').text = 'weekly'
        ET.SubElement(url, 'priority').text = '0.6'
    # Sale page
    url = ET.SubElement(urlset, 'url')
    ET.SubElement(url, 'loc').text = url_for('sale', _external=True)
    ET.SubElement(url, 'lastmod').text = datetime.datetime.utcnow().date().isoformat()
    ET.SubElement(url, 'changefreq').text = 'weekly'
    ET.SubElement(url, 'priority').text = '0.5'
    # New arrivals
    url = ET.SubElement(urlset, 'url')
    ET.SubElement(url, 'loc').text = url_for('new_arrivals', _external=True)
    ET.SubElement(url, 'lastmod').text = datetime.datetime.utcnow().date().isoformat()
    ET.SubElement(url, 'changefreq').text = 'weekly'
    ET.SubElement(url, 'priority').text = '0.5'
    xml_str = ET.tostring(urlset, encoding='utf-8', method='xml')
    return Response(xml_str, mimetype='application/xml')

@app.route('/robots.txt')
def robots_txt():
    """Generate robots.txt file for search engines"""
    robots_content = f"""User-agent: *
Allow: /
Disallow: /admin/
Disallow: /api/
Disallow: /cart
Disallow: /checkout
Disallow: /login
Disallow: /register
Disallow: /wishlist
Disallow: /profile
Disallow: /logout
Disallow: /send_test_email
Disallow: /send_offer
Disallow: /test_send_email/

Sitemap: {url_for('sitemap', _external=True)}
User-agent: Googlebot
Allow: /
Disallow: /admin/
Disallow: /api/
Crawl-delay: 1

User-agent: Bingbot
Allow: /
Disallow: /admin/
Disallow: /api/
Crawl-delay: 1"""
    return Response(robots_content, mimetype='text/plain')


def verify_and_fix_database_schema():
    """
    Verify that all database tables have the correct schema.
    Automatically fixes common schema issues like missing columns or tables.
    This provides a permanent fix for schema mismatch errors.
    """
    import sqlite3
    
    db_path = os.path.join(basedir, 'site.db')
    
    if not os.path.exists(db_path):
        print("Database does not exist yet, skipping schema verification.")
        return True
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        # Check if user_activity table exists and has correct columns
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user_activity'")
        if cursor.fetchone():
            cursor.execute("PRAGMA table_info(user_activity)")
            columns = {col[1] for col in cursor.fetchall()}
            
            # Check if 'id' column is missing (common issue)
            if 'id' not in columns:
                print("⚠️ user_activity table missing 'id' column. Fixing...")
                
                # Drop and recreate the table with correct schema
                cursor.execute("DROP TABLE IF EXISTS user_activity")
                cursor.execute("""
                    CREATE TABLE user_activity (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        session_id VARCHAR(128),
                        activity_type VARCHAR(50) NOT NULL,
                        product_id INTEGER,
                        details TEXT,
                        timestamp DATETIME,
                        FOREIGN KEY (user_id) REFERENCES user(id),
                        FOREIGN KEY (product_id) REFERENCES product(id)
                    )
                """)
                cursor.execute("CREATE INDEX IF NOT EXISTS ix_user_activity_activity_type ON user_activity(activity_type)")
                conn.commit()
                print("✓ user_activity table fixed successfully!")
        
        # Check other tables (add more as needed)
        tables_to_check = ['user', 'product', 'order', 'order_item', 'review', 'wishlist', 'promotion', 'customer_segment']
        for table_name in tables_to_check:
            cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
            if cursor.fetchone():
                cursor.execute(f"PRAGMA table_info({table_name})")
                columns = {col[1] for col in cursor.fetchall()}
                if 'id' not in columns:
                    print(f"⚠️ {table_name} table missing 'id' column. Please run db_migrate.py --force-recreate")
        
        print("✓ Database schema verification completed.")
        return True
        
    except Exception as e:
        print(f"⚠️ Schema verification error: {e}")
        return False
    finally:
        conn.close()

def init_app():
    with app.app_context():
        try:
            # First verify and fix any schema issues
            verify_and_fix_database_schema()
            
            db.create_all()
            print("Database tables created successfully.")
            add_sample_products()
            print("Sample products added successfully.")
            
            # Initialize recommender engine
            global recommender
            recommender = AdvancedRecommenderEngine(db_path=os.path.join(basedir, 'site.db'))
            print("AI Recommender Engine initialized successfully.")
            
            # Run image compression directly instead of in a thread
            # compress_images_parallel(os.path.join(basedir, 'static'), max_workers=os.cpu_count())
            print("Image compression skipped for faster startup.")
            print("Image compression completed.")
            
        except Exception as e:
            print(f"Error during app initialization: {e}")

@app.route('/send_test_email')
def send_test_email():
    msg = Message('Hello from Luxe E-commerce!',
                  sender='your@gmail.com',
                  recipients=['user@example.com'])
    msg.body = 'This is a test email!'
    mail.send(msg)
    return 'Email sent!'

@rq.job
def send_async_email(subject, recipients, body, html=None):
    msg = Message(subject, sender=app.config['MAIL_USERNAME'], recipients=recipients) # type: ignore
    msg.body = body
    if html:
        msg.html = html
    with app.app_context():
        mail.send(msg)

@app.route('/send_offer')
def send_offer():
    user_emails = [u.email for u in User.query.all()]
    send_async_email.queue(
        'Special Offer!',
        user_emails,
        'Check out our new products and discounts!'
    )
    return 'Offer emails are being sent in the background!'

# Utility: Send new product/discount/wishlist alert to a user
# Usage: call this function and queue the job

def send_new_product_email(user, product):
    subject = f"New Product: {product.name} at Luxe E-commerce!"
    body = f"Hi {user.username},\n\nCheck out our new product: {product.name}!\n{product.description}\nPrice: ${product.price}\n"
    send_async_email.queue(subject, [user.email], body)

def send_high_value_customer_promo_email(user):
    subject = "Exclusive Offer Just For You, High-Value Customer!"
    body = f"Hi {user.username},\n\nAs one of our most valued customers, we have a special offer just for you!\n\nEnjoy 20% off your next purchase using code HVC20 at checkout. This offer is valid for a limited time!\n\nShop now: {url_for('home', _external=True)}\n\nThank you for being a loyal customer!\nLuxe E-commerce Team"
    send_async_email.queue(subject, [user.email], body)

# Example route to test background email
@app.route('/test_send_email/<int:user_id>/<int:product_id>')
def test_send_email(user_id, product_id):
    user = User.query.get_or_404(user_id)
    product = Product.query.get_or_404(product_id)
    send_new_product_email(user, product)
    return f"Email to {user.email} queued!"

# Removed duplicate route - the main SEO worker route is defined above

@app.route('/admin/send_hvc_promo/<int:user_id>', methods=['POST'])
@admin_login_required
def admin_send_hvc_promo(user_id):
    user = User.query.get_or_404(user_id)
    send_high_value_customer_promo_email(user)
    flash(f'Exclusive promotion email queued for {user.email}!', 'success')
    return redirect(url_for('admin_high_value_customers'))

class SendTargetedPromotionForm(FlaskForm):
    segment = SelectField('Select Customer Segment', validators=[DataRequired()])
    promotion = SelectField('Select Promotion', validators=[DataRequired()])
    submit = SubmitField('Send Promotion')

@app.route('/admin/send_targeted_promotion', methods=['GET', 'POST'])
@admin_login_required
def admin_send_targeted_promotion():
    try:
        form = SendTargetedPromotionForm()

        # Get segments with error handling
        try:
            segments = CustomerSegment.query.all()
        except Exception as e:
            print(f"Error fetching segments: {e}")
            segments = []
            flash('Error loading customer segments. Please contact administrator.', 'danger')
        
        form.segment.choices = [
            ('All Users', 'All Users'),
            ('High-Value Customers', 'High-Value Customers'),
            ('Loyal Customers', 'Loyal Customers')
        ] + [(s.name, s.name) for s in segments]

        # Get promotions with error handling
        try:
            promotions = Promotion.query.filter_by(is_active=True).all()
        except Exception as e:
            print(f"Error fetching promotions: {e}")
            promotions = []
            flash('Error loading promotions. Please contact administrator.', 'danger')
            
        form.promotion.choices = [(str(p.id), p.name) for p in promotions]
        
        # Check if no promotions are available
        if not promotions:
            flash('No active promotions available. Please create a promotion first.', 'warning')
            return render_template('admin_send_targeted_promotion.html', form=form, title='Send Targeted Promotion')

        if form.validate_on_submit():
            selected_segment_name = form.segment.data
            selected_promotion_id = int(form.promotion.data)

            promotion = Promotion.query.get(selected_promotion_id)
            if not promotion:
                flash('Selected promotion not found.', 'danger')
                return redirect(url_for('admin_send_targeted_promotion'))

            users_in_segment = get_users_in_segment(selected_segment_name)
            eligible_users = []

            if not users_in_segment:
                flash(f'No users found in segment: {selected_segment_name}.', 'info')
                return redirect(url_for('admin_send_targeted_promotion'))

            # Filter users based on promotion requirements (minimum_order_value, restricted_payment_methods)
            for user in users_in_segment:
                user_total_spent = db.session.query(db.func.sum(Order.total_price)).\
                                    filter(Order.user_id == user.id, Order.payment_status == 'Paid').\
                                    scalar() or 0.0
                
                # Check minimum order value
                if promotion.minimum_order_value and user_total_spent < promotion.minimum_order_value:
                    continue # Skip user if they don't meet minimum order value
                
                # Check restricted payment methods
                if promotion.restricted_payment_methods:
                    restricted_methods = [m.strip() for m in promotion.restricted_payment_methods.split(',')]
                    # To apply this restriction, we need to know the user's preferred payment method
                    # or apply it as a condition for the promotion itself, not for sending the email.
                    # For sending email, we assume the promo code will be validated at checkout.
                    # For now, we will assume this is a condition to be checked at checkout when the user uses the promo code.
                    # If you want to strictly filter users for email based on past payment methods, that would require more complex logic.
                    pass # No user filtering based on restricted payment methods for email sending right now

                eligible_users.append(user)

            if not eligible_users:
                flash(f'No users in segment "{selected_segment_name}" meet the promotion criteria.', 'warning')
                return redirect(url_for('admin_send_targeted_promotion'))

            # Prepare and queue emails for each eligible user in the segment
            for user in eligible_users:
                subject = f"Exclusive Offer: {promotion.name} at Luxe E-commerce!"
                body = f"""
Hi {user.username},

As a valued member of our {selected_segment_name} group, we have a special offer just for you!

Promotion Name: {promotion.name}
Promo Code: {promotion.code}
Discount: {promotion.discount_percentage:.0f}%
Valid Until: {promotion.valid_until.strftime('%Y-%m-%d') if promotion.valid_until else 'No expiration'}
Minimum Order Value: ${promotion.minimum_order_value:.2f}
Restricted Payment Methods: {promotion.restricted_payment_methods if promotion.restricted_payment_methods else 'None'}

Shop now and save: {url_for('home', _external=True)}

Thank you for your continued support!
Luxe E-commerce Team
"""
                send_async_email.queue(subject, [user.email], body)

            flash(f'Targeted promotion "{promotion.name}" queued for {len(eligible_users)} users in segment "{selected_segment_name}".', 'success')
            return redirect(url_for('admin_send_targeted_promotion'))

        return render_template('admin_send_targeted_promotion.html', form=form, title='Send Targeted Promotion')
    
    except Exception as e:
        print(f"Error in admin_send_targeted_promotion: {e}")
        flash('An error occurred while processing the request. Please try again.', 'danger')
        return redirect(url_for('admin_dashboard'))

# AI Recommender API Endpoints
@app.route('/api/recommendations/<int:user_id>', methods=['GET'])
def get_recommendations(user_id):
    """Get personalized recommendations for a user"""
    try:
        if not recommender:
            return jsonify({'error': 'Recommender engine not initialized'}), 500
        
        # Get user from database
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Get recommendations
        recommendations = recommender.get_recommendations(user_id, num_recommendations=8)
        
        # Format recommendations for frontend
        formatted_recommendations = []
        for rec in recommendations:
            product = Product.query.get(rec['product_id'])
            if product:
                formatted_recommendations.append({
                    'id': product.id,
                    'name': product.name,
                    'price': product.price,
                    'original_price': product.original_price,
                    'image_url': product.image_url1,
                    'category': product.category,
                    'score': rec['score'],
                    'reason': rec['reason'],
                    'url': url_for('product_detail', product_id=product.id)
                })
        
        return jsonify({
            'recommendations': formatted_recommendations,
            'user_id': user_id,
            'count': len(formatted_recommendations)
        })
    
    except Exception as e:
        print(f"Error getting recommendations: {e}")
        return jsonify({'error': 'Failed to get recommendations'}), 500

@app.route('/api/recommendations/anonymous', methods=['GET'])
def get_anonymous_recommendations():
    """Get recommendations for anonymous users based on popular/trending items"""
    try:
        if not recommender:
            return jsonify({'error': 'Recommender engine not initialized'}), 500
        
        # Get session ID for anonymous tracking
        session_id = session.get('session_id')
        if not session_id:
            session_id = str(uuid.uuid4())
            session['session_id'] = session_id
        
        # Get anonymous recommendations
        recommendations = recommender.get_anonymous_recommendations(session_id, num_recommendations=8)
        
        # Format recommendations for frontend
        formatted_recommendations = []
        for rec in recommendations:
            product = Product.query.get(rec['product_id'])
            if product:
                formatted_recommendations.append({
                    'id': product.id,
                    'name': product.name,
                    'price': product.price,
                    'original_price': product.original_price,
                    'image_url': product.image_url1,
                    'category': product.category,
                    'score': rec['score'],
                    'reason': rec['reason'],
                    'url': url_for('product_detail', product_id=product.id)
                })
        
        return jsonify({
            'recommendations': formatted_recommendations,
            'session_id': session_id,
            'count': len(formatted_recommendations)
        })
    
    except Exception as e:
        print(f"Error getting anonymous recommendations: {e}")
        return jsonify({'error': 'Failed to get recommendations'}), 500

@app.route('/api/recommendations/similar/<int:product_id>', methods=['GET'])
def get_similar_products(product_id):
    """Get products similar to a given product"""
    try:
        if not recommender:
            return jsonify({'error': 'Recommender engine not initialized'}), 500
        
        # Check if product exists
        product = Product.query.get(product_id)
        if not product:
            return jsonify({'error': 'Product not found'}), 404
        
        # Get similar products
        similar_products = recommender.get_similar_products(product_id, num_recommendations=6)
        
        # Format similar products for frontend
        formatted_similar = []
        for sim in similar_products:
            similar_product = Product.query.get(sim['product_id'])
            if similar_product:
                formatted_similar.append({
                    'id': similar_product.id,
                    'name': similar_product.name,
                    'price': similar_product.price,
                    'original_price': similar_product.original_price,
                    'image_url': similar_product.image_url1,
                    'category': similar_product.category,
                    'similarity_score': sim['score'],
                    'url': url_for('product_detail', product_id=similar_product.id)
                })
        
        return jsonify({
            'similar_products': formatted_similar,
            'base_product_id': product_id,
            'count': len(formatted_similar)
        })
    
    except Exception as e:
        print(f"Error getting similar products: {e}")
        return jsonify({'error': 'Failed to get similar products'}), 500

@app.route('/api/track_interaction', methods=['POST'])
def track_interaction():
    """Track user interaction with recommendations"""
    try:
        if not recommender:
            return jsonify({'error': 'Recommender engine not initialized'}), 500
        
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No data provided'}), 400
        
        user_id = data.get('user_id')
        session_id = data.get('session_id')
        product_id = data.get('product_id')
        interaction_type = data.get('interaction_type')
        
        if not product_id or not interaction_type:
            return jsonify({'error': 'Product ID and interaction type are required'}), 400
        
        # Use current user if authenticated, otherwise use session
        if current_user.is_authenticated:
            user_id = current_user.id
        elif not session_id:
            session_id = session.get('session_id')
            if not session_id:
                session_id = str(uuid.uuid4())
                session['session_id'] = session_id
        
        # Track the interaction
        recommender.track_interaction(
            user_id=user_id,
            session_id=session_id,
            product_id=product_id,
            interaction_type=interaction_type
        )
        
        # Also track in our existing activity system
        track_activity(interaction_type, product_id=product_id, details=data.get('details'))
        
        return jsonify({'status': 'success', 'message': 'Interaction tracked'})
    
    except Exception as e:
        print(f"Error tracking interaction: {e}")
        return jsonify({'error': 'Failed to track interaction'}), 500

@app.route('/api/retrain_model', methods=['POST'])
@admin_login_required
def retrain_model():
    """Retrain the recommendation model (admin only)"""
    try:
        if not recommender:
            return jsonify({'error': 'Recommender engine not initialized'}), 500
        
        # Start retraining in background
        import threading
        threading.Thread(target=recommender.retrain_model, daemon=True).start()
        
        return jsonify({'status': 'success', 'message': 'Model retraining started'})
    
    except Exception as e:
        print(f"Error retraining model: {e}")
        return jsonify({'error': 'Failed to start model retraining'}), 500


# === Application Entry Point ===
# This MUST be at the very end of the file so all routes are registered first
if __name__ == '__main__':
    init_app()
    app.run(debug=True, use_reloader=False)