"""
Main routes blueprint for the Luxe E-commerce application.
Handles home page, authentication, cart, wishlist, and general user routes.
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request, session, jsonify, current_app
from flask_login import login_user, logout_user, current_user, login_required
from datetime import datetime, timedelta
import json
import os
from werkzeug.security import generate_password_hash

from .models import db, User, Product, CartItem, WishlistItem, Order, OrderItem, Promotion, Review, UserInteraction

main = Blueprint('main', __name__)


def get_or_create_session_id():
    """Get or create a session ID for anonymous users."""
    if 'session_id' not in session:
        session['session_id'] = f"anon_{datetime.utcnow().timestamp()}_{os.urandom(8).hex()}"
    return session['session_id']


@main.route('/')
def home():
    """Home page with featured products, new arrivals, and categories."""
    featured_products = Product.query.filter_by(is_featured=True).limit(8).all()
    new_arrivals = Product.query.filter_by(is_new=True).order_by(Product.created_at.desc()).limit(8).all()
    
    # Get unique categories
    categories = db.session.query(Product.category).distinct().all()
    categories = [c[0] for c in categories]
    
    # Get on-sale products (with discount)
    sale_products = Product.query.filter(
        Product.original_price > Product.price
    ).limit(8).all()
    
    return render_template('home.html',
                         featured_products=featured_products,
                         new_arrivals=new_arrivals,
                         categories=categories,
                         sale_products=sale_products)


@main.route('/register', methods=['GET', 'POST'])
def register():
    """User registration route."""
    if current_user.is_authenticated:
        return redirect(url_for('main.account'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        # Validation
        if not username or not email or not password:
            flash('All fields are required.', 'error')
            return render_template('register.html')
        
        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return render_template('register.html')
        
        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'error')
            return render_template('register.html')
        
        # Check if user exists
        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'error')
            return render_template('register.html')
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'error')
            return render_template('register.html')
        
        # Create new user
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('main.login'))
    
    return render_template('register.html')


@main.route('/login', methods=['GET', 'POST'])
def login():
    """User login route."""
    if current_user.is_authenticated:
        return redirect(url_for('main.account'))
    
    if request.method == 'POST':
        username_or_email = request.form.get('username_or_email', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember', False)
        
        # Find user by username or email
        user = User.query.filter(
            (User.username == username_or_email) | (User.email == username_or_email)
        ).first()
        
        if user and user.check_password(password):
            login_user(user, remember=remember)
            next_page = request.args.get('next')
            flash('Login successful!', 'success')
            return redirect(next_page if next_page else url_for('main.account'))
        else:
            flash('Invalid username/email or password.', 'error')
    
    return render_template('login.html')


@main.route('/logout')
@login_required
def logout():
    """User logout route."""
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.home'))


@main.route('/account')
@login_required
def account():
    """User account page."""
    orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
    wishlist_items = WishlistItem.query.filter_by(user_id=current_user.id).all()
    
    return render_template('account.html', orders=orders, wishlist_items=wishlist_items)


@main.route('/cart')
def cart():
    """Shopping cart page."""
    session_id = get_or_create_session_id()
    
    # Get cart items for logged-in user or anonymous session
    if current_user.is_authenticated:
        cart_items = CartItem.query.filter_by(user_id=current_user.id).all()
    else:
        cart_items = CartItem.query.filter_by(session_id=session_id).all()
    
    total = sum(item.product.price * item.quantity for item in cart_items)
    
    return render_template('cart.html', cart_items=cart_items, total=total)


@main.route('/add_to_cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    """Add product to cart."""
    product = Product.query.get_or_404(product_id)
    quantity = int(request.form.get('quantity', 1))
    session_id = get_or_create_session_id()
    
    # Determine user identifier
    if current_user.is_authenticated:
        user_id = current_user.id
        cart_item = CartItem.query.filter_by(user_id=user_id, product_id=product_id).first()
    else:
        user_id = None
        cart_item = CartItem.query.filter_by(session_id=session_id, product_id=product_id).first()
    
    if cart_item:
        cart_item.quantity += quantity
        flash(f'Updated {product.name} quantity in cart.', 'success')
    else:
        cart_item = CartItem(
            session_id=session_id if not current_user.is_authenticated else None,
            user_id=user_id,
            product_id=product_id,
            quantity=quantity
        )
        db.session.add(cart_item)
        flash(f'{product.name} added to cart.', 'success')
    
    db.session.commit()
    
    # Track interaction
    if current_user.is_authenticated or session_id:
        interaction = UserInteraction(
            user_id=current_user.id if current_user.is_authenticated else None,
            session_id=session_id if not current_user.is_authenticated else None,
            product_id=product_id,
            interaction_type='add_to_cart'
        )
        db.session.add(interaction)
        db.session.commit()
    
    # Return JSON for AJAX requests
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        cart_count = CartItem.query.filter(
            (CartItem.user_id == current_user.id) if current_user.is_authenticated 
            else (CartItem.session_id == session_id)
        ).count()
        return jsonify({'success': True, 'cart_count': cart_count})
    
    return redirect(request.referrer or url_for('main.cart'))


@main.route('/remove_from_cart/<int:product_id>', methods=['POST'])
def remove_from_cart(product_id):
    """Remove product from cart."""
    session_id = get_or_create_session_id()
    
    if current_user.is_authenticated:
        cart_item = CartItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    else:
        cart_item = CartItem.query.filter_by(session_id=session_id, product_id=product_id).first()
    
    if cart_item:
        db.session.delete(cart_item)
        db.session.commit()
        flash('Item removed from cart.', 'success')
    
    return redirect(request.referrer or url_for('main.cart'))


@main.route('/update_cart/<int:product_id>', methods=['POST'])
def update_cart(product_id):
    """Update cart item quantity."""
    quantity = int(request.form.get('quantity', 1))
    session_id = get_or_create_session_id()
    
    if current_user.is_authenticated:
        cart_item = CartItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    else:
        cart_item = CartItem.query.filter_by(session_id=session_id, product_id=product_id).first()
    
    if cart_item:
        if quantity <= 0:
            db.session.delete(cart_item)
            flash('Item removed from cart.', 'success')
        else:
            cart_item.quantity = quantity
            flash('Cart updated.', 'success')
        db.session.commit()
    
    return redirect(url_for('main.cart'))


@main.route('/wishlist')
@login_required
def wishlist():
    """User wishlist page."""
    wishlist_items = WishlistItem.query.filter_by(user_id=current_user.id).all()
    return render_template('wishlist.html', wishlist_items=wishlist_items)


@main.route('/wishlist/add/<int:product_id>', methods=['POST'])
@login_required
def add_to_wishlist(product_id):
    """Add product to wishlist."""
    product = Product.query.get_or_404(product_id)
    
    existing = WishlistItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    if not existing:
        wishlist_item = WishlistItem(user_id=current_user.id, product_id=product_id)
        db.session.add(wishlist_item)
        db.session.commit()
        flash(f'{product.name} added to wishlist.', 'success')
        
        # Track interaction
        interaction = UserInteraction(
            user_id=current_user.id,
            product_id=product_id,
            interaction_type='wishlist'
        )
        db.session.add(interaction)
        db.session.commit()
    else:
        flash(f'{product.name} is already in your wishlist.', 'info')
    
    return redirect(request.referrer or url_for('main.wishlist'))


@main.route('/wishlist/remove/<int:product_id>', methods=['POST'])
@login_required
def remove_from_wishlist(product_id):
    """Remove product from wishlist."""
    wishlist_item = WishlistItem.query.filter_by(user_id=current_user.id, product_id=product_id).first()
    if wishlist_item:
        db.session.delete(wishlist_item)
        db.session.commit()
        flash('Item removed from wishlist.', 'success')
    
    return redirect(url_for('main.wishlist'))


@main.route('/search')
def search():
    """Product search page."""
    query = request.args.get('q', '').strip()
    category = request.args.get('category', '')
    
    results = Product.query
    
    if query:
        results = results.filter(
            db.or_(
                Product.name.ilike(f'%{query}%'),
                Product.description.ilike(f'%{query}%'),
                Product.category.ilike(f'%{query}%')
            )
        )
    
    if category:
        results = results.filter_by(category=category)
    
    results = results.all()
    
    # Get unique categories for filter
    categories = db.session.query(Product.category).distinct().all()
    categories = [c[0] for c in categories]
    
    return render_template('search.html', 
                         products=results, 
                         query=query, 
                         selected_category=category,
                         categories=categories)


@main.route('/category/<string:category_name>')
def show_category(category_name):
    """Category page."""
    products = Product.query.filter_by(category=category_name).all()
    return render_template('category.html', 
                         category_name=category_name, 
                         products=products)


@main.route('/new')
def new_arrivals():
    """New arrivals page."""
    products = Product.query.filter_by(is_new=True).order_by(Product.created_at.desc()).all()
    return render_template('new_arrivals.html', products=products)


@main.route('/sale')
def sale():
    """Sale page with discounted products."""
    products = Product.query.filter(
        Product.original_price > Product.price
    ).all()
    return render_template('sale.html', products=products)


@main.route('/product/<int:product_id>', methods=['GET', 'POST'])
def product_detail(product_id):
    """Product detail page with reviews."""
    product = Product.query.get_or_404(product_id)
    reviews = Review.query.filter_by(product_id=product_id, is_approved=True).all()
    
    # Get similar products (same category, excluding current product)
    similar_products = Product.query.filter(
        Product.category == product.category,
        Product.id != product_id
    ).limit(4).all()
    
    # Track view interaction
    session_id = get_or_create_session_id()
    interaction = UserInteraction(
        user_id=current_user.id if current_user.is_authenticated else None,
        session_id=session_id if not current_user.is_authenticated else None,
        product_id=product_id,
        interaction_type='view'
    )
    db.session.add(interaction)
    db.session.commit()
    
    if request.method == 'POST':
        if not current_user.is_authenticated:
            flash('Please log in to write a review.', 'error')
            return redirect(url_for('main.login'))
        
        rating = int(request.form.get('rating', 0))
        comment = request.form.get('comment', '').strip()
        
        if rating < 1 or rating > 5:
            flash('Rating must be between 1 and 5.', 'error')
            return redirect(url_for('main.product_detail', product_id=product_id))
        
        # Check if user already reviewed this product
        existing_review = Review.query.filter_by(
            user_id=current_user.id, 
            product_id=product_id
        ).first()
        
        if existing_review:
            flash('You have already reviewed this product.', 'info')
        else:
            review = Review(
                user_id=current_user.id,
                product_id=product_id,
                rating=rating,
                comment=comment
            )
            db.session.add(review)
            
            # Update product rating
            product.review_count += 1
            total_rating = sum(r.rating for r in Review.query.filter_by(product_id=product_id).all())
            product.rating = total_rating / product.review_count
            
            db.session.commit()
            flash('Review submitted successfully!', 'success')
        
        return redirect(url_for('main.product_detail', product_id=product_id))
    
    return render_template('product_detail.html', 
                         product=product, 
                         reviews=reviews, 
                         similar_products=similar_products)


@main.route('/api/cart/count')
def get_cart_count():
    """API endpoint to get cart item count."""
    session_id = get_or_create_session_id()
    
    if current_user.is_authenticated:
        count = CartItem.query.filter_by(user_id=current_user.id).count()
    else:
        count = CartItem.query.filter_by(session_id=session_id).count()
    
    return jsonify({'count': count})


@main.route('/checkout', methods=['GET', 'POST'])
def checkout():
    """Checkout page."""
    session_id = get_or_create_session_id()
    
    if current_user.is_authenticated:
        cart_items = CartItem.query.filter_by(user_id=current_user.id).all()
    else:
        cart_items = CartItem.query.filter_by(session_id=session_id).all()
    
    if not cart_items:
        flash('Your cart is empty.', 'warning')
        return redirect(url_for('main.cart'))
    
    total = sum(item.product.price * item.quantity for item in cart_items)
    
    # Apply promo code if exists
    promo_code = session.get('promo_code')
    promo_discount = 0
    if promo_code:
        promotion = Promotion.query.filter_by(code=promo_code, is_active=True).first()
        if promotion and promotion.is_valid():
            if promotion.discount_type == 'percentage':
                promo_discount = total * (promotion.discount_value / 100)
                if promotion.max_discount and promo_discount > promotion.max_discount:
                    promo_discount = promotion.max_discount
            else:
                promo_discount = promotion.discount_value
    
    final_total = total - promo_discount
    
    if request.method == 'POST':
        # Create order
        order = Order(
            user_id=current_user.id if current_user.is_authenticated else None,
            order_number=Order.generate_order_number(),
            total_amount=final_total,
            payment_method=request.form.get('payment_method', 'cod'),
            shipping_address=request.form.get('shipping_address'),
            billing_address=request.form.get('billing_address'),
            status='pending'
        )
        db.session.add(order)
        db.session.flush()  # Get order ID
        
        # Create order items
        for item in cart_items:
            order_item = OrderItem(
                order_id=order.id,
                product_id=item.product_id,
                quantity=item.quantity,
                price_at_purchase=item.product.price
            )
            db.session.add(order_item)
            
            # Update product stock
            item.product.stock -= item.quantity
        
        # Clear cart
        for item in cart_items:
            db.session.delete(item)
        
        # Update promotion usage
        if promo_code:
            promotion = Promotion.query.filter_by(code=promo_code).first()
            if promotion:
                promotion.usage_count += 1
        
        db.session.commit()
        
        # Clear promo code from session
        if 'promo_code' in session:
            del session['promo_code']
        
        flash(f'Order placed successfully! Order number: {order.order_number}', 'success')
        return redirect(url_for('main.order_confirmation', order_id=order.id))
    
    return render_template('checkout.html', 
                         cart_items=cart_items, 
                         total=total, 
                         promo_discount=promo_discount,
                         final_total=final_total)


@main.route('/order_confirmation/<int:order_id>')
def order_confirmation(order_id):
    """Order confirmation page."""
    order = Order.query.get_or_404(order_id)
    return render_template('order_confirmation.html', order=order)


@main.route('/apply_promo', methods=['POST'])
def apply_promo():
    """Apply promotion code."""
    code = request.form.get('code', '').strip().upper()
    promotion = Promotion.query.filter_by(code=code, is_active=True).first()
    
    if promotion and promotion.is_valid():
        session['promo_code'] = code
        flash(f'Promo code "{code}" applied successfully!', 'success')
    else:
        flash('Invalid or expired promo code.', 'error')
    
    return redirect(request.referrer or url_for('main.checkout'))


@main.route('/remove_promo', methods=['POST'])
def remove_promo():
    """Remove promotion code."""
    if 'promo_code' in session:
        del session['promo_code']
        flash('Promo code removed.', 'info')
    
    return redirect(request.referrer or url_for('main.checkout'))
