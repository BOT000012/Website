"""
Database models for the Luxe E-commerce application.
Separated from routes for better maintainability.
"""
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import uuid

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """User model for customer accounts."""
    __tablename__ = 'user'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)
    
    # Relationships
    orders = db.relationship('Order', backref='user', lazy='dynamic')
    reviews = db.relationship('Review', backref='user', lazy='dynamic')
    wishlist_items = db.relationship('WishlistItem', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<User {self.username}>'


class Product(db.Model):
    """Product model for e-commerce items."""
    __tablename__ = 'product'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    original_price = db.Column(db.Float)  # For discounts
    category = db.Column(db.String(100), nullable=False, index=True)
    image_url = db.Column(db.String(500))
    images = db.Column(db.Text)  # JSON string of multiple image URLs
    stock = db.Column(db.Integer, default=0)
    rating = db.Column(db.Float, default=0.0)
    review_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_new = db.Column(db.Boolean, default=False)
    is_featured = db.Column(db.Boolean, default=False)
    seo_description = db.Column(db.Text)
    meta_keywords = db.Column(db.String(500))
    
    # Relationships
    reviews = db.relationship('Review', backref='product', lazy='dynamic', cascade='all, delete-orphan')
    cart_items = db.relationship('CartItem', backref='product', lazy='dynamic', cascade='all, delete-orphan')
    wishlist_items = db.relationship('WishlistItem', backref='product', lazy='dynamic', cascade='all, delete-orphan')
    order_items = db.relationship('OrderItem', backref='product', lazy='dynamic')
    
    def __repr__(self):
        return f'<Product {self.name}>'
    
    @property
    def discount_percentage(self):
        if self.original_price and self.original_price > self.price:
            return round(((self.original_price - self.price) / self.original_price) * 100, 2)
        return 0
    
    @property
    def image_list(self):
        import json
        if self.images:
            try:
                return json.loads(self.images)
            except:
                return [self.images] if self.images else []
        return [self.image_url] if self.image_url else []


class Category(db.Model):
    """Product category model."""
    __tablename__ = 'category'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    description = db.Column(db.Text)
    image_url = db.Column(db.String(500))
    parent_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=True)
    
    # Relationships
    children = db.relationship('Category', backref=db.backref('parent', remote_side=[id]))
    
    def __repr__(self):
        return f'<Category {self.name}>'


class Review(db.Model):
    """Product review model."""
    __tablename__ = 'review'
    
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_approved = db.Column(db.Boolean, default=True)
    
    def __repr__(self):
        return f'<Review {self.id} for Product {self.product_id}>'


class CartItem(db.Model):
    """Shopping cart item model."""
    __tablename__ = 'cart_item'
    
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.String(100), index=True)  # For anonymous users
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    quantity = db.Column(db.Integer, default=1)
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<CartItem {self.product_id} x{self.quantity}>'


class WishlistItem(db.Model):
    """Wishlist item model."""
    __tablename__ = 'wishlist_item'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    __table_args__ = (db.UniqueConstraint('user_id', 'product_id', name='unique_wishlist_item'),)
    
    def __repr__(self):
        return f'<WishlistItem {self.product_id} for User {self.user_id}>'


class Order(db.Model):
    """Order model for purchase tracking."""
    __tablename__ = 'order'
    
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(50), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    status = db.Column(db.String(50), default='pending')  # pending, processing, shipped, delivered, cancelled
    total_amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(50))  # stripe, paypal, cod, easypaisa, jazzcash
    payment_status = db.Column(db.String(50), default='pending')  # pending, paid, failed, refunded
    shipping_address = db.Column(db.Text)
    billing_address = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    tracking_number = db.Column(db.String(100))
    notes = db.Column(db.Text)
    
    # Relationships
    items = db.relationship('OrderItem', backref='order', lazy='dynamic', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<Order {self.order_number}>'
    
    @staticmethod
    def generate_order_number():
        return f"ORD-{datetime.utcnow().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"


class OrderItem(db.Model):
    """Order item model for individual products in an order."""
    __tablename__ = 'order_item'
    
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)
    price_at_purchase = db.Column(db.Float, nullable=False)
    
    def __repr__(self):
        return f'<OrderItem {self.product_id} x{self.quantity} in Order {self.order_id}>'


class Promotion(db.Model):
    """Promotion/discount code model."""
    __tablename__ = 'promotion'
    
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    description = db.Column(db.String(200))
    discount_type = db.Column(db.String(20), nullable=False)  # percentage, fixed
    discount_value = db.Column(db.Float, nullable=False)
    min_order_value = db.Column(db.Float, default=0)
    max_discount = db.Column(db.Float)
    valid_from = db.Column(db.DateTime)
    valid_until = db.Column(db.DateTime)
    usage_limit = db.Column(db.Integer)
    usage_count = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    applicable_categories = db.Column(db.Text)  # JSON string of category names
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Promotion {self.code}>'
    
    def is_valid(self):
        from datetime import datetime
        now = datetime.utcnow()
        if not self.is_active:
            return False
        if self.valid_from and now < self.valid_from:
            return False
        if self.valid_until and now > self.valid_until:
            return False
        if self.usage_limit and self.usage_count >= self.usage_limit:
            return False
        return True


class CustomerSegment(db.Model):
    """Customer segmentation for targeted marketing."""
    __tablename__ = 'customer_segment'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text)
    criteria = db.Column(db.Text)  # JSON string defining segment criteria
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    users = db.relationship('User', secondary='segment_user', backref='segments')
    
    def __repr__(self):
        return f'<CustomerSegment {self.name}>'


class SegmentUser(db.Model):
    """Association table for users and segments."""
    __tablename__ = 'segment_user'
    
    id = db.Column(db.Integer, primary_key=True)
    segment_id = db.Column(db.Integer, db.ForeignKey('customer_segment.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    __table_args__ = (db.UniqueConstraint('segment_id', 'user_id', name='unique_segment_user'),)


class UserInteraction(db.Model):
    """User interaction tracking for recommendations."""
    __tablename__ = 'user_interaction'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    session_id = db.Column(db.String(100), index=True)  # For anonymous users
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    interaction_type = db.Column(db.String(50), nullable=False)  # view, click, add_to_cart, purchase, wishlist
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    details = db.Column(db.Text)  # JSON string with additional context
    
    def __repr__(self):
        return f'<UserInteraction {self.interaction_type} by User {self.user_id}>'


class SEOAnalytics(db.Model):
    """SEO performance tracking."""
    __tablename__ = 'seo_analytics'
    
    id = db.Column(db.Integer, primary_key=True)
    page_url = db.Column(db.String(500), nullable=False, index=True)
    page_title = db.Column(db.String(200))
    meta_description = db.Column(db.Text)
    keywords = db.Column(db.String(500))
    organic_traffic = db.Column(db.Integer, default=0)
    bounce_rate = db.Column(db.Float)
    avg_time_on_page = db.Column(db.Float)  # in seconds
    ranking_position = db.Column(db.Integer)
    last_crawled = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<SEOAnalytics {self.page_url}>'


class SupportTicket(db.Model):
    """Customer support ticket system."""
    __tablename__ = 'support_ticket'
    
    id = db.Column(db.Integer, primary_key=True)
    ticket_number = db.Column(db.String(50), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(50), default='open')  # open, in_progress, resolved, closed
    priority = db.Column(db.String(20), default='medium')  # low, medium, high, urgent
    assigned_to = db.Column(db.Integer, db.ForeignKey('admin_user.id'), nullable=True)
    category = db.Column(db.String(100))  # billing, shipping, product, technical, other
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    
    # Relationships
    messages = db.relationship('TicketMessage', backref='ticket', lazy='dynamic', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<SupportTicket {self.ticket_number}>'
    
    @staticmethod
    def generate_ticket_number():
        return f"TKT-{datetime.utcnow().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


class TicketMessage(db.Model):
    """Messages within a support ticket."""
    __tablename__ = 'ticket_message'
    
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey('support_ticket.id'), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin_user.id'), nullable=True)
    message = db.Column(db.Text, nullable=False)
    is_internal = db.Column(db.Boolean, default=False)  # Internal notes
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<TicketMessage {self.id} for Ticket {self.ticket_id}>'


class InventoryAlert(db.Model):
    """Low stock alerts and inventory management."""
    __tablename__ = 'inventory_alert'
    
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False, index=True)
    threshold = db.Column(db.Integer, default=10)  # Alert when stock falls below this
    current_stock = db.Column(db.Integer, nullable=False)
    alert_type = db.Column(db.String(50), default='low_stock')  # low_stock, out_of_stock, reorder_point
    is_resolved = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    notes = db.Column(db.Text)
    
    def __repr__(self):
        return f'<InventoryAlert Product {self.product_id}>'


class Supplier(db.Model):
    """Supplier management for inventory."""
    __tablename__ = 'supplier'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    contact_name = db.Column(db.String(100))
    email = db.Column(db.String(120))
    phone = db.Column(db.String(50))
    address = db.Column(db.Text)
    website = db.Column(db.String(200))
    products_supplied = db.Column(db.Text)  # JSON string of product IDs
    rating = db.Column(db.Float, default=0.0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Supplier {self.name}>'


class Banner(db.Model):
    """Homepage and promotional banners."""
    __tablename__ = 'banner'
    
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    image_url = db.Column(db.String(500), nullable=False)
    link_url = db.Column(db.String(500))
    position = db.Column(db.String(50), default='homepage_hero')  # homepage_hero, category_top, sidebar
    is_active = db.Column(db.Boolean, default=True)
    display_order = db.Column(db.Integer, default=0)
    start_date = db.Column(db.DateTime)
    end_date = db.Column(db.DateTime)
    click_count = db.Column(db.Integer, default=0)
    impression_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Banner {self.title}>'


class BlogPost(db.Model):
    """Blog content management."""
    __tablename__ = 'blog_post'
    
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(300), nullable=False)
    slug = db.Column(db.String(300), unique=True, nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    excerpt = db.Column(db.Text)
    author_id = db.Column(db.Integer, db.ForeignKey('admin_user.id'), nullable=True)
    featured_image = db.Column(db.String(500))
    category = db.Column(db.String(100))
    tags = db.Column(db.Text)  # JSON string of tags
    is_published = db.Column(db.Boolean, default=False)
    published_at = db.Column(db.DateTime)
    view_count = db.Column(db.Integer, default=0)
    seo_description = db.Column(db.Text)
    meta_keywords = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<BlogPost {self.title}>'


class EmailTemplate(db.Model):
    """Email templates for marketing automation."""
    __tablename__ = 'email_template'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(300), nullable=False)
    template_type = db.Column(db.String(50), nullable=False)  # welcome, order_confirmation, promotional, abandoned_cart
    body_html = db.Column(db.Text, nullable=False)
    body_text = db.Column(db.Text)
    variables = db.Column(db.Text)  # JSON string of available variables
    is_active = db.Column(db.Boolean, default=True)
    last_used = db.Column(db.DateTime)
    send_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<EmailTemplate {self.name}>'


class AuditLog(db.Model):
    """Activity audit trails for admin actions."""
    __tablename__ = 'audit_log'
    
    id = db.Column(db.Integer, primary_key=True)
    admin_user_id = db.Column(db.Integer, db.ForeignKey('admin_user.id'), nullable=True, index=True)
    action = db.Column(db.String(100), nullable=False)  # create, update, delete, login, logout
    entity_type = db.Column(db.String(50), nullable=False)  # product, order, user, promotion
    entity_id = db.Column(db.Integer)
    old_value = db.Column(db.Text)  # JSON string of previous state
    new_value = db.Column(db.Text)  # JSON string of new state
    ip_address = db.Column(db.String(50))
    user_agent = db.Column(db.String(500))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    
    def __repr__(self):
        return f'<AuditLog {self.action} on {self.entity_type} by Admin {self.admin_user_id}>'


class AdminUser(UserMixin, db.Model):
    """Admin user model for multi-admin support with roles."""
    __tablename__ = 'admin_user'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(50), default='editor')  # super_admin, admin, editor, viewer
    permissions = db.Column(db.Text)  # JSON string of permissions
    is_active = db.Column(db.Boolean, default=True)
    last_login = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    assigned_tickets = db.relationship('SupportTicket', backref='assigned_admin', lazy='dynamic')
    sent_messages = db.relationship('TicketMessage', backref='sender_admin', lazy='dynamic')
    blog_posts = db.relationship('BlogPost', backref='author', lazy='dynamic')
    audit_logs = db.relationship('AuditLog', backref='admin_user', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def has_permission(self, permission):
        import json
        if self.role == 'super_admin':
            return True
        if self.permissions:
            try:
                perms = json.loads(self.permissions)
                return permission in perms
            except:
                pass
        return False
    
    def __repr__(self):
        return f'<AdminUser {self.username} ({self.role})>'


class LoyaltyProgram(db.Model):
    """Customer loyalty and rewards program."""
    __tablename__ = 'loyalty_program'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False, index=True)
    points_balance = db.Column(db.Integer, default=0)
    tier = db.Column(db.String(50), default='bronze')  # bronze, silver, gold, platinum
    total_points_earned = db.Column(db.Integer, default=0)
    total_points_redeemed = db.Column(db.Integer, default=0)
    member_since = db.Column(db.DateTime, default=datetime.utcnow)
    last_activity = db.Column(db.DateTime)
    
    # Relationships
    transactions = db.relationship('LoyaltyTransaction', backref='loyalty_program', lazy='dynamic', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<LoyaltyProgram User {self.user_id} - {self.tier}>'
    
    @staticmethod
    def get_tier_thresholds():
        return {'bronze': 0, 'silver': 1000, 'gold': 5000, 'platinum': 10000}
    
    def update_tier(self):
        thresholds = self.get_tier_thresholds()
        if self.total_points_earned >= thresholds['platinum']:
            self.tier = 'platinum'
        elif self.total_points_earned >= thresholds['gold']:
            self.tier = 'gold'
        elif self.total_points_earned >= thresholds['silver']:
            self.tier = 'silver'
        else:
            self.tier = 'bronze'


class LoyaltyTransaction(db.Model):
    """Individual loyalty point transactions."""
    __tablename__ = 'loyalty_transaction'
    
    id = db.Column(db.Integer, primary_key=True)
    loyalty_program_id = db.Column(db.Integer, db.ForeignKey('loyalty_program.id'), nullable=False, index=True)
    transaction_type = db.Column(db.String(50), nullable=False)  # earn, redeem, adjust, expire
    points = db.Column(db.Integer, nullable=False)
    description = db.Column(db.String(300))
    reference_type = db.Column(db.String(50))  # order, review, signup, referral
    reference_id = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<LoyaltyTransaction {self.transaction_type} {self.points} points>'


class Affiliate(db.Model):
    """Affiliate program management."""
    __tablename__ = 'affiliate'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False, index=True)
    affiliate_code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    commission_rate = db.Column(db.Float, default=0.05)  # 5% default
    total_earnings = db.Column(db.Float, default=0.0)
    paid_earnings = db.Column(db.Float, default=0.0)
    pending_earnings = db.Column(db.Float, default=0.0)
    is_active = db.Column(db.Boolean, default=True)
    payment_method = db.Column(db.String(50))  # bank_transfer, paypal, stripe
    payment_details = db.Column(db.Text)  # JSON string of payment info
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    referrals = db.relationship('AffiliateReferral', backref='affiliate', lazy='dynamic', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<Affiliate {self.affiliate_code}>'
    
    @staticmethod
    def generate_affiliate_code(user_id):
        return f"AFF-{user_id}-{uuid.uuid4().hex[:8].upper()}"


class AffiliateReferral(db.Model):
    """Track affiliate referrals and conversions."""
    __tablename__ = 'affiliate_referral'
    
    id = db.Column(db.Integer, primary_key=True)
    affiliate_id = db.Column(db.Integer, db.ForeignKey('affiliate.id'), nullable=False, index=True)
    referred_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=True)
    commission_earned = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(50), default='pending')  # pending, converted, paid, cancelled
    clicked_at = db.Column(db.DateTime, default=datetime.utcnow)
    converted_at = db.Column(db.DateTime)
    
    def __repr__(self):
        return f'<AffiliateReferral {self.affiliate_id} -> Order {self.order_id}>'


class ABTest(db.Model):
    """A/B testing for promotions and content."""
    __tablename__ = 'ab_test'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    test_type = db.Column(db.String(50), nullable=False)  # promotion, banner, email, landing_page
    variant_a = db.Column(db.Text, nullable=False)  # JSON configuration
    variant_b = db.Column(db.Text, nullable=False)  # JSON configuration
    traffic_split = db.Column(db.Float, default=0.5)  # Percentage for variant A
    is_active = db.Column(db.Boolean, default=False)
    start_date = db.Column(db.DateTime)
    end_date = db.Column(db.DateTime)
    winner = db.Column(db.String(10))  # A, B, or null if inconclusive
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    results = db.relationship('ABTestResult', backref='ab_test', lazy='dynamic', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<ABTest {self.name}>'


class ABTestResult(db.Model):
    """Results for A/B test variants."""
    __tablename__ = 'ab_test_result'
    
    id = db.Column(db.Integer, primary_key=True)
    ab_test_id = db.Column(db.Integer, db.ForeignKey('ab_test.id'), nullable=False, index=True)
    variant = db.Column(db.String(10), nullable=False)  # A or B
    impressions = db.Column(db.Integer, default=0)
    clicks = db.Column(db.Integer, default=0)
    conversions = db.Column(db.Integer, default=0)
    revenue = db.Column(db.Float, default=0.0)
    date = db.Column(db.Date, nullable=False)
    
    __table_args__ = (db.UniqueConstraint('ab_test_id', 'variant', 'date', name='unique_ab_test_result'),)
    
    def __repr__(self):
        return f'<ABTestResult {self.variant} on {self.date}>'
