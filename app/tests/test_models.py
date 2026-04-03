"""
Unit tests for the Luxe E-commerce application.
Tests models, routes, and core functionality.
"""
import pytest
from datetime import datetime, timedelta

from app.blueprints.models import User, Product, Promotion, Order, Review


class TestUserModel:
    """Tests for User model."""
    
    def test_create_user(self, user_factory):
        """Test user creation."""
        user = user_factory(username='testuser', email='test@example.com')
        assert user.username == 'testuser'
        assert user.email == 'test@example.com'
        assert user.check_password('password123')
        assert not user.check_password('wrongpassword')
    
    def test_user_password_hashing(self, app, db):
        """Test that passwords are properly hashed."""
        user = User(username='hashuser', email='hash@test.com')
        user.set_password('securepassword')
        
        assert user.password_hash != 'securepassword'
        assert user.check_password('securepassword')
        assert not user.check_password('SecurePassword')  # Case sensitive
    
    def test_user_repr(self, user_factory):
        """Test user string representation."""
        user = user_factory(username='repruser')
        assert repr(user) == '<User repruser>'
    
    def test_unique_username(self, user_factory):
        """Test that usernames must be unique."""
        user_factory(username='uniqueuser')
        
        with pytest.raises(Exception):
            user_factory(username='uniqueuser')
    
    def test_unique_email(self, user_factory):
        """Test that emails must be unique."""
        user_factory(username='user1', email='same@test.com')
        
        with pytest.raises(Exception):
            user_factory(username='user2', email='same@test.com')


class TestProductModel:
    """Tests for Product model."""
    
    def test_create_product(self, product_factory):
        """Test product creation."""
        product = product_factory(name='Test Widget', price=49.99, category='Gadgets')
        assert product.name == 'Test Widget'
        assert product.price == 49.99
        assert product.category == 'Gadgets'
        assert product.stock == 100
    
    def test_product_discount_percentage(self, product_factory):
        """Test discount percentage calculation."""
        product = product_factory(
            name='Sale Item',
            price=75.00,
            original_price=100.00
        )
        assert product.discount_percentage == 25.0
    
    def test_product_no_discount(self, product_factory):
        """Test product without discount."""
        product = product_factory(name='Regular Item', price=50.00)
        assert product.discount_percentage == 0
    
    def test_product_image_list(self, product_factory):
        """Test image list property."""
        import json
        images = ['img1.jpg', 'img2.jpg', 'img3.jpg']
        product = product_factory(
            name='Multi Image Product',
            images=json.dumps(images)
        )
        assert product.image_list == images
    
    def test_product_repr(self, product_factory):
        """Test product string representation."""
        product = product_factory(name='Repr Product')
        assert repr(product) == '<Product Repr Product>'


class TestPromotionModel:
    """Tests for Promotion model."""
    
    def test_create_promotion(self, promotion_factory):
        """Test promotion creation."""
        promo = promotion_factory(code='SAVE20', discount_value=20)
        assert promo.code == 'SAVE20'
        assert promo.discount_type == 'percentage'
        assert promo.discount_value == 20
        assert promo.is_active
    
    def test_promotion_is_valid(self, promotion_factory):
        """Test promotion validity check."""
        # Valid promotion
        valid_promo = promotion_factory(
            code='VALID',
            valid_from=datetime.utcnow() - timedelta(days=1),
            valid_until=datetime.utcnow() + timedelta(days=30),
            usage_limit=100,
            is_active=True
        )
        assert valid_promo.is_valid()
    
    def test_promotion_expired(self, promotion_factory):
        """Test expired promotion."""
        expired_promo = promotion_factory(
            code='EXPIRED',
            valid_until=datetime.utcnow() - timedelta(days=1),
            is_active=True
        )
        assert not expired_promo.is_valid()
    
    def test_promotion_not_started(self, promotion_factory):
        """Test promotion that hasn't started yet."""
        future_promo = promotion_factory(
            code='FUTURE',
            valid_from=datetime.utcnow() + timedelta(days=1),
            is_active=True
        )
        assert not future_promo.is_valid()
    
    def test_promotion_usage_limit_reached(self, promotion_factory):
        """Test promotion with usage limit reached."""
        limited_promo = promotion_factory(
            code='LIMITED',
            usage_limit=5,
            is_active=True
        )
        limited_promo.usage_count = 5
        from app.blueprints.models import db
        db.session.commit()
        assert not limited_promo.is_valid()
    
    def test_promotion_inactive(self, promotion_factory):
        """Test inactive promotion."""
        inactive_promo = promotion_factory(
            code='INACTIVE',
            is_active=False
        )
        assert not inactive_promo.is_valid()


class TestOrderModel:
    """Tests for Order model."""
    
    def test_order_number_generation(self):
        """Test order number generation."""
        order_number = Order.generate_order_number()
        assert order_number.startswith('ORD-')
        assert len(order_number) == 22  # ORD-YYYYMMDD-XXXXXXXX
    
    def test_order_creation(self, order_factory, user_factory):
        """Test order creation."""
        user = user_factory()
        order = order_factory(user=user, total_amount=150.00, status='pending')
        
        assert order.user_id == user.id
        assert order.total_amount == 150.00
        assert order.status == 'pending'
        assert order.payment_status == 'pending'
        assert order.order_number.startswith('ORD-')
    
    def test_order_repr(self, order_factory):
        """Test order string representation."""
        order = order_factory(total_amount=100.00)
        assert f'<Order {order.order_number}>' == repr(order)


class TestReviewModel:
    """Tests for Review model."""
    
    def test_create_review(self, app, db, user_factory, product_factory):
        """Test review creation."""
        user = user_factory()
        product = product_factory()
        
        review = Review(
            user_id=user.id,
            product_id=product.id,
            rating=5,
            comment='Excellent product!'
        )
        db.session.add(review)
        db.session.commit()
        
        assert review.rating == 5
        assert review.comment == 'Excellent product!'
        assert review.is_approved
    
    def test_review_rating_range(self, app, db, user_factory, product_factory):
        """Test that review rating should be validated (application level)."""
        user = user_factory()
        product = product_factory()
        
        # Database doesn't enforce range, but application should
        review = Review(
            user_id=user.id,
            product_id=product.id,
            rating=6  # Invalid rating
        )
        db.session.add(review)
        # This will succeed at DB level, validation should happen in route
        db.session.commit()
        
        assert review.rating == 6  # DB allows it


class TestCartItemModel:
    """Tests for CartItem model."""
    
    def test_add_to_cart(self, app, db, user_factory, product_factory):
        """Test adding item to cart."""
        from app.blueprints.models import CartItem
        
        user = user_factory()
        product = product_factory()
        
        cart_item = CartItem(
            user_id=user.id,
            product_id=product.id,
            quantity=2
        )
        db.session.add(cart_item)
        db.session.commit()
        
        assert cart_item.quantity == 2
        assert cart_item.product == product
    
    def test_cart_item_repr(self, app, db, user_factory, product_factory):
        """Test cart item string representation."""
        from app.blueprints.models import CartItem
        
        user = user_factory()
        product = product_factory()
        
        cart_item = CartItem(
            user_id=user.id,
            product_id=product.id,
            quantity=3
        )
        db.session.add(cart_item)
        db.session.commit()
        
        assert f'<CartItem {product.id} x3>' == repr(cart_item)
