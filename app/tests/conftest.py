"""
Test fixtures and utilities for the Luxe E-commerce application.
Provides reusable test setup, teardown, and factory functions.
"""
import pytest
from datetime import datetime, timedelta
import json

from app import create_app
from app.blueprints.models import db, User, Product, Order, OrderItem, Promotion, Review, CartItem


@pytest.fixture
def app():
    """Create application for testing."""
    app = create_app('testing')
    
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    """Create test client."""
    return app.test_client()


@pytest.fixture
def runner(app):
    """Create test CLI runner."""
    return app.test_cli_runner()


@pytest.fixture
def user_factory(app):
    """Factory to create test users."""
    def _create_user(username=None, email=None, password='password123', is_admin=False):
        import random
        if not username:
            username = f'testuser_{random.randint(1000, 9999)}'
        if not email:
            email = f'{username}@test.com'
        
        user = User(
            username=username,
            email=email,
            is_admin=is_admin
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user
    
    return _create_user


@pytest.fixture
def product_factory(app):
    """Factory to create test products."""
    def _create_product(name=None, price=99.99, category='Electronics', stock=100, **kwargs):
        import random
        if not name:
            name = f'Test Product {random.randint(1000, 9999)}'
        
        product = Product(
            name=name,
            price=price,
            category=category,
            stock=stock,
            description=kwargs.get('description', 'Test product description'),
            image_url=kwargs.get('image_url', '/static/images/placeholder.jpg'),
            rating=kwargs.get('rating', 0.0),
            review_count=kwargs.get('review_count', 0),
            is_new=kwargs.get('is_new', False),
            is_featured=kwargs.get('is_featured', False)
        )
        db.session.add(product)
        db.session.commit()
        return product
    
    return _create_product


@pytest.fixture
def order_factory(app, user_factory, product_factory):
    """Factory to create test orders."""
    def _create_order(user=None, total_amount=0, status='pending', payment_status='pending'):
        if not user:
            user = user_factory()
        
        order = Order(
            user_id=user.id,
            order_number=Order.generate_order_number(),
            total_amount=total_amount,
            status=status,
            payment_status=payment_status,
            shipping_address='123 Test St, Test City, TC 12345',
            billing_address='123 Test St, Test City, TC 12345'
        )
        db.session.add(order)
        db.session.flush()
        
        # Add order items if total_amount is specified
        if total_amount > 0:
            product = product_factory(price=total_amount)
            order_item = OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=1,
                price_at_purchase=total_amount
            )
            db.session.add(order_item)
        
        db.session.commit()
        return order
    
    return _create_order


@pytest.fixture
def promotion_factory(app):
    """Factory to create test promotions."""
    def _create_promotion(code=None, discount_type='percentage', discount_value=10, **kwargs):
        import random
        if not code:
            code = f'TEST{random.randint(1000, 9999)}'
        
        promotion = Promotion(
            code=code,
            discount_type=discount_type,
            discount_value=discount_value,
            description=kwargs.get('description', 'Test promotion'),
            min_order_value=kwargs.get('min_order_value', 0),
            max_discount=kwargs.get('max_discount', None),
            valid_from=kwargs.get('valid_from', datetime.utcnow() - timedelta(days=1)),
            valid_until=kwargs.get('valid_until', datetime.utcnow() + timedelta(days=30)),
            usage_limit=kwargs.get('usage_limit', None),
            is_active=kwargs.get('is_active', True)
        )
        db.session.add(promotion)
        db.session.commit()
        return promotion
    
    return _create_promotion


@pytest.fixture
def authenticated_client(client, user_factory):
    """Create authenticated test client."""
    user = user_factory()
    
    with client.session_transaction() as sess:
        sess['_user_id'] = str(user.id)
        sess['_fresh'] = True
    
    return client, user


@pytest.fixture
def admin_client(client, user_factory):
    """Create admin authenticated test client."""
    admin_user = user_factory(username='admin', email='admin@test.com', is_admin=True)
    
    with client.session_transaction() as sess:
        sess['admin_logged_in'] = True
        sess['admin_user_id'] = admin_user.id
    
    return client, admin_user


@pytest.fixture
def sample_products(app, product_factory):
    """Create a set of sample products for testing."""
    categories = ['Electronics', 'Clothing', 'Home', 'Sports', 'Books']
    products = []
    
    for i in range(20):
        product = product_factory(
            name=f'Product {i+1}',
            category=categories[i % len(categories)],
            price=10.0 + (i * 5),
            stock=50 + i,
            rating=3.0 + (i % 3),
            review_count=i * 2,
            is_new=(i < 5),
            is_featured=(i < 3)
        )
        products.append(product)
    
    return products


@pytest.fixture
def sample_data(app, user_factory, product_factory, order_factory, promotion_factory):
    """Create comprehensive sample data for integration tests."""
    # Create users
    users = [
        user_factory(username=f'user{i}', email=f'user{i}@test.com')
        for i in range(5)
    ]
    
    # Create products
    products = [
        product_factory(
            name=f'Sample Product {i}',
            category=['Electronics', 'Clothing', 'Home'][i % 3],
            price=50.0 + (i * 10),
            stock=20 + i
        )
        for i in range(10)
    ]
    
    # Create orders
    orders = [
        order_factory(user=users[i % len(users)], total_amount=products[i].price, status='completed', payment_status='paid')
        for i in range(5)
    ]
    
    # Create promotions
    promotions = [
        promotion_factory(code=f'SAVE{i*10}', discount_value=i*10)
        for i in range(1, 4)
    ]
    
    return {
        'users': users,
        'products': products,
        'orders': orders,
        'promotions': promotions
    }
