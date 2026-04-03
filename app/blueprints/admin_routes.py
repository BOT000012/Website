"""
Admin routes blueprint for the Luxe E-commerce application.
Handles admin dashboard, product management, promotions, and analytics.
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request, session, current_app
from flask_login import login_required, current_user
from functools import wraps
from datetime import datetime, timedelta
import json
import os

from .models import db, User, Product, Order, Promotion, CustomerSegment, Review, SEOAnalytics, UserInteraction
from ..utils.decorators import admin_required

admin = Blueprint('admin', __name__)


@admin.route('/login', methods=['GET', 'POST'])
def login():
    """Admin login page."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        # Check against admin user or environment variable
        admin_user = User.query.filter_by(username=username, is_admin=True).first()
        
        if admin_user and admin_user.check_password(password):
            session['admin_logged_in'] = True
            session['admin_user_id'] = admin_user.id
            flash('Admin login successful!', 'success')
            return redirect(url_for('admin.dashboard'))
        
        # Fallback to environment variable for initial setup
        admin_password = current_app.config.get('ADMIN_PASSWORD', 'change-me')
        if username == 'admin' and password == admin_password:
            session['admin_logged_in'] = True
            flash('Admin login successful! Consider creating an admin user in the database.', 'success')
            return redirect(url_for('admin.dashboard'))
        
        flash('Invalid admin credentials.', 'error')
    
    return render_template('admin/login.html')


@admin.route('/logout')
def logout():
    """Admin logout."""
    session.pop('admin_logged_in', None)
    session.pop('admin_user_id', None)
    flash('Admin session ended.', 'info')
    return redirect(url_for('admin.login'))


@admin.route('/dashboard')
@admin_required
def dashboard():
    """Admin dashboard with overview statistics."""
    # Get statistics
    total_products = Product.query.count()
    total_orders = Order.query.count()
    total_users = User.query.filter_by(is_admin=False).count()
    total_revenue = db.session.query(db.func.sum(Order.total_amount)).filter(
        Order.payment_status == 'paid'
    ).scalar() or 0
    
    # Recent orders
    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(10).all()
    
    # Low stock products
    low_stock_products = Product.query.filter(Product.stock < 10).order_by(Product.stock).limit(5).all()
    
    # Pending reviews
    pending_reviews = Review.query.filter_by(is_approved=False).count()
    
    return render_template('admin/dashboard.html',
                         total_products=total_products,
                         total_orders=total_orders,
                         total_users=total_users,
                         total_revenue=total_revenue,
                         recent_orders=recent_orders,
                         low_stock_products=low_stock_products,
                         pending_reviews=pending_reviews)


@admin.route('/products')
@admin_required
def products():
    """List all products."""
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    products = Product.query.order_by(Product.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('admin/products.html', products=products)


@admin.route('/product/add', methods=['GET', 'POST'])
@admin_required
def add_product():
    """Add new product."""
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        price = float(request.form.get('price', 0))
        original_price = request.form.get('original_price', '')
        category = request.form.get('category', '').strip()
        stock = int(request.form.get('stock', 0))
        is_new = request.form.get('is_new') == 'on'
        is_featured = request.form.get('is_featured') == 'on'
        
        if not name or not category or price <= 0:
            flash('Name, category, and valid price are required.', 'error')
            return redirect(url_for('admin.add_product'))
        
        # Handle image upload (simplified - in production use secure upload)
        image_url = request.form.get('image_url', '')
        images = request.form.get('images', '')  # JSON string
        
        product = Product(
            name=name,
            description=description,
            price=price,
            original_price=float(original_price) if original_price else None,
            category=category,
            image_url=image_url,
            images=images,
            stock=stock,
            is_new=is_new,
            is_featured=is_featured
        )
        
        db.session.add(product)
        db.session.commit()
        
        flash(f'Product "{name}" added successfully!', 'success')
        return redirect(url_for('admin.products'))
    
    return render_template('admin/product_form.html', product=None)


@admin.route('/product/<int:product_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit_product(product_id):
    """Edit existing product."""
    product = Product.query.get_or_404(product_id)
    
    if request.method == 'POST':
        product.name = request.form.get('name', '').strip()
        product.description = request.form.get('description', '').strip()
        product.price = float(request.form.get('price', 0))
        product.original_price = float(request.form.get('original_price', 0)) or None
        product.category = request.form.get('category', '').strip()
        product.stock = int(request.form.get('stock', 0))
        product.is_new = request.form.get('is_new') == 'on'
        product.is_featured = request.form.get('is_featured') == 'on'
        product.image_url = request.form.get('image_url', '')
        product.images = request.form.get('images', '')
        
        db.session.commit()
        
        flash(f'Product "{product.name}" updated successfully!', 'success')
        return redirect(url_for('admin.products'))
    
    return render_template('admin/product_form.html', product=product)


@admin.route('/product/<int:product_id>/delete', methods=['POST'])
@admin_required
def delete_product(product_id):
    """Delete product."""
    product = Product.query.get_or_404(product_id)
    name = product.name
    
    db.session.delete(product)
    db.session.commit()
    
    flash(f'Product "{name}" deleted successfully!', 'success')
    return redirect(url_for('admin.products'))


@admin.route('/orders')
@admin_required
def orders():
    """List all orders."""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    per_page = 20
    
    query = Order.query.order_by(Order.created_at.desc())
    
    if status:
        query = query.filter_by(status=status)
    
    orders = query.paginate(page=page, per_page=per_page, error_out=False)
    
    return render_template('admin/orders.html', orders=orders, current_status=status)


@admin.route('/order/<int:order_id>')
@admin_required
def order_detail(order_id):
    """Order detail page."""
    order = Order.query.get_or_404(order_id)
    return render_template('admin/order_detail.html', order=order)


@admin.route('/order/<int:order_id>/update_status', methods=['POST'])
@admin_required
def update_order_status(order_id):
    """Update order status."""
    order = Order.query.get_or_404(order_id)
    new_status = request.form.get('status', '')
    tracking_number = request.form.get('tracking_number', '')
    
    if new_status:
        order.status = new_status
        if tracking_number:
            order.tracking_number = tracking_number
        order.updated_at = datetime.utcnow()
        db.session.commit()
        flash(f'Order {order.order_number} status updated to {new_status}.', 'success')
    
    return redirect(url_for('admin.order_detail', order_id=order_id))


@admin.route('/promotions')
@admin_required
def promotions():
    """List all promotions."""
    promotions = Promotion.query.order_by(Promotion.created_at.desc()).all()
    return render_template('admin/promotions.html', promotions=promotions)


@admin.route('/promotion/add', methods=['GET', 'POST'])
@admin_required
def add_promotion():
    """Add new promotion."""
    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        description = request.form.get('description', '').strip()
        discount_type = request.form.get('discount_type', 'percentage')
        discount_value = float(request.form.get('discount_value', 0))
        min_order_value = float(request.form.get('min_order_value', 0))
        max_discount = request.form.get('max_discount', '')
        valid_from = request.form.get('valid_from', '')
        valid_until = request.form.get('valid_until', '')
        usage_limit = request.form.get('usage_limit', '')
        applicable_categories = request.form.get('applicable_categories', '')
        
        if not code or discount_value <= 0:
            flash('Code and valid discount value are required.', 'error')
            return redirect(url_for('admin.add_promotion'))
        
        # Check if code already exists
        if Promotion.query.filter_by(code=code).first():
            flash('Promotion code already exists.', 'error')
            return redirect(url_for('admin.add_promotion'))
        
        promotion = Promotion(
            code=code,
            description=description,
            discount_type=discount_type,
            discount_value=discount_value,
            min_order_value=min_order_value,
            max_discount=float(max_discount) if max_discount else None,
            valid_from=datetime.strptime(valid_from, '%Y-%m-%d') if valid_from else None,
            valid_until=datetime.strptime(valid_until, '%Y-%m-%d') if valid_until else None,
            usage_limit=int(usage_limit) if usage_limit else None,
            applicable_categories=applicable_categories
        )
        
        db.session.add(promotion)
        db.session.commit()
        
        flash(f'Promotion "{code}" created successfully!', 'success')
        return redirect(url_for('admin.promotions'))
    
    return render_template('admin/promotion_form.html', promotion=None)


@admin.route('/promotion/<int:promotion_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit_promotion(promotion_id):
    """Edit promotion."""
    promotion = Promotion.query.get_or_404(promotion_id)
    
    if request.method == 'POST':
        promotion.code = request.form.get('code', '').strip().upper()
        promotion.description = request.form.get('description', '').strip()
        promotion.discount_type = request.form.get('discount_type', 'percentage')
        promotion.discount_value = float(request.form.get('discount_value', 0))
        promotion.min_order_value = float(request.form.get('min_order_value', 0))
        promotion.max_discount = float(request.form.get('max_discount', 0)) or None
        promotion.valid_from = datetime.strptime(request.form.get('valid_from', ''), '%Y-%m-%d') if request.form.get('valid_from', '') else None
        promotion.valid_until = datetime.strptime(request.form.get('valid_until', ''), '%Y-%m-%d') if request.form.get('valid_until', '') else None
        promotion.usage_limit = int(request.form.get('usage_limit', 0)) or None
        promotion.is_active = request.form.get('is_active') == 'on'
        
        db.session.commit()
        
        flash(f'Promotion "{promotion.code}" updated successfully!', 'success')
        return redirect(url_for('admin.promotions'))
    
    return render_template('admin/promotion_form.html', promotion=promotion)


@admin.route('/promotion/<int:promotion_id>/delete', methods=['POST'])
@admin_required
def delete_promotion(promotion_id):
    """Delete promotion."""
    promotion = Promotion.query.get_or_404(promotion_id)
    code = promotion.code
    
    db.session.delete(promotion)
    db.session.commit()
    
    flash(f'Promotion "{code}" deleted successfully!', 'success')
    return redirect(url_for('admin.promotions'))


@admin.route('/customers')
@admin_required
def customers():
    """List all customers."""
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    users = User.query.filter_by(is_admin=False).order_by(User.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    return render_template('admin/customers.html', users=users)


@admin.route('/segments')
@admin_required
def segments():
    """List customer segments."""
    segments = CustomerSegment.query.all()
    return render_template('admin/segments.html', segments=segments)


@admin.route('/segment/add', methods=['GET', 'POST'])
@admin_required
def add_segment():
    """Add customer segment."""
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        criteria = request.form.get('criteria', '{}')  # JSON string
        
        if not name:
            flash('Segment name is required.', 'error')
            return redirect(url_for('admin.add_segment'))
        
        segment = CustomerSegment(
            name=name,
            description=description,
            criteria=criteria
        )
        
        db.session.add(segment)
        db.session.commit()
        
        flash(f'Segment "{name}" created successfully!', 'success')
        return redirect(url_for('admin.segments'))
    
    return render_template('admin/segment_form.html', segment=None)


@admin.route('/reviews')
@admin_required
def reviews():
    """Manage product reviews."""
    page = request.args.get('page', 1, type=int)
    show_pending = request.args.get('pending', False)
    per_page = 20
    
    query = Review.query.order_by(Review.created_at.desc())
    
    if show_pending:
        query = query.filter_by(is_approved=False)
    
    reviews = query.paginate(page=page, per_page=per_page, error_out=False)
    
    return render_template('admin/reviews.html', reviews=reviews, show_pending=show_pending)


@admin.route('/review/<int:review_id>/approve', methods=['POST'])
@admin_required
def approve_review(review_id):
    """Approve a review."""
    review = Review.query.get_or_404(review_id)
    review.is_approved = True
    db.session.commit()
    
    flash('Review approved.', 'success')
    return redirect(url_for('admin.reviews', pending=True))


@admin.route('/review/<int:review_id>/delete', methods=['POST'])
@admin_required
def delete_review(review_id):
    """Delete a review."""
    review = Review.query.get_or_404(review_id)
    db.session.delete(review)
    db.session.commit()
    
    flash('Review deleted.', 'success')
    return redirect(url_for('admin.reviews'))


@admin.route('/analytics')
@admin_required
def analytics():
    """Analytics dashboard."""
    # Sales over time (last 30 days)
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    recent_orders = Order.query.filter(
        Order.created_at >= thirty_days_ago,
        Order.payment_status == 'paid'
    ).all()
    
    daily_sales = {}
    for order in recent_orders:
        date = order.created_at.strftime('%Y-%m-%d')
        daily_sales[date] = daily_sales.get(date, 0) + order.total_amount
    
    # Top products
    top_products = db.session.query(
        Product.name,
        db.func.sum(OrderItem.quantity).label('total_sold')
    ).join(OrderItem).group_by(Product.id).order_by(
        db.func.sum(OrderItem.quantity).desc()
    ).limit(10).all()
    
    # Customer statistics
    total_customers = User.query.filter_by(is_admin=False).count()
    returning_customers = db.session.query(User.id).join(Order).distinct().count()
    
    return render_template('admin/analytics.html',
                         daily_sales=daily_sales,
                         top_products=top_products,
                         total_customers=total_customers,
                         returning_customers=returning_customers)


@admin.route('/seo_analytics')
@admin_required
def seo_analytics():
    """SEO analytics page."""
    seo_data = SEOAnalytics.query.order_by(SEOAnalytics.last_crawled.desc()).all()
    return render_template('admin/seo_analytics.html', seo_data=seo_data)
