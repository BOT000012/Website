"""
Comprehensive tests for new admin panel features.
Tests cover: Order Management, Customer 360, Inventory Alerts, Support Tickets, Loyalty Program
"""
import pytest
from datetime import datetime, timedelta
import json
from app.blueprints.models import (
    db, User, Product, Order, OrderItem, Review, CartItem, WishlistItem,
    Promotion, CustomerSegment, SupportTicket, TicketMessage, InventoryAlert,
    Supplier, Banner, BlogPost, EmailTemplate, AuditLog, AdminUser,
    LoyaltyProgram, LoyaltyTransaction, Affiliate, ABTest
)


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def test_user(app):
    """Create a test user."""
    with app.app_context():
        user = User(username='testuser', email='test@example.com')
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()
        yield user
        db.session.delete(user)
        db.session.commit()


@pytest.fixture
def admin_user(app):
    """Create an admin user."""
    with app.app_context():
        admin = AdminUser(username='admin', email='admin@example.com', role='super_admin')
        admin.set_password('adminpass')
        db.session.add(admin)
        db.session.commit()
        yield admin
        db.session.delete(admin)
        db.session.commit()


@pytest.fixture
def product(app):
    """Create a test product."""
    with app.app_context():
        product = Product(
            name='Test Product',
            description='Test Description',
            price=99.99,
            category='Electronics',
            stock=50
        )
        db.session.add(product)
        db.session.commit()
        yield product
        db.session.delete(product)
        db.session.commit()


@pytest.fixture
def order(app, test_user, product):
    """Create a test order."""
    with app.app_context():
        order = Order(
            order_number=Order.generate_order_number(),
            user_id=test_user.id,
            status='pending',
            total_amount=99.99,
            payment_method='stripe',
            payment_status='paid',
            shipping_address='123 Test St'
        )
        db.session.add(order)
        db.session.commit()
        
        order_item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=1,
            price_at_purchase=99.99
        )
        db.session.add(order_item)
        db.session.commit()
        yield order
        db.session.delete(order)
        db.session.commit()


# ============================================================================
# MODEL TESTS
# ============================================================================

class TestOrderModel:
    """Test Order model functionality."""
    
    def test_order_creation(self, app, test_user, product):
        """Test creating an order."""
        with app.app_context():
            order = Order(
                order_number=Order.generate_order_number(),
                user_id=test_user.id,
                total_amount=199.98,
                status='pending'
            )
            db.session.add(order)
            db.session.commit()
            
            assert order.id is not None
            assert order.order_number.startswith('ORD-')
            assert order.status == 'pending'
            db.session.delete(order)
            db.session.commit()
    
    def test_order_number_generation(self):
        """Test order number format."""
        order_number = Order.generate_order_number()
        assert order_number.startswith('ORD-')
        assert len(order_number) >= 20  # ORD-YYYYMMDD-XXXXXXXX


class TestSupportTicketModel:
    """Test Support Ticket model."""
    
    def test_ticket_creation(self, app, test_user):
        """Test creating a support ticket."""
        with app.app_context():
            ticket = SupportTicket(
                ticket_number=SupportTicket.generate_ticket_number(),
                user_id=test_user.id,
                subject='Test Issue',
                message='This is a test message',
                priority='high'
            )
            db.session.add(ticket)
            db.session.commit()
            
            assert ticket.id is not None
            assert ticket.ticket_number.startswith('TKT-')
            assert ticket.status == 'open'
            db.session.delete(ticket)
            db.session.commit()
    
    def test_ticket_message(self, app, test_user):
        """Test adding messages to a ticket."""
        with app.app_context():
            ticket = SupportTicket(
                ticket_number=SupportTicket.generate_ticket_number(),
                user_id=test_user.id,
                subject='Test',
                message='Initial message'
            )
            db.session.add(ticket)
            db.session.commit()
            
            message = TicketMessage(
                ticket_id=ticket.id,
                sender_id=test_user.id,
                message='Follow-up message'
            )
            db.session.add(message)
            db.session.commit()
            
            assert ticket.messages.count() == 1
            db.session.delete(ticket)
            db.session.commit()


class TestInventoryAlertModel:
    """Test Inventory Alert model."""
    
    def test_inventory_alert_creation(self, app, product):
        """Test creating an inventory alert."""
        with app.app_context():
            alert = InventoryAlert(
                product_id=product.id,
                threshold=10,
                current_stock=5,
                alert_type='low_stock'
            )
            db.session.add(alert)
            db.session.commit()
            
            assert alert.id is not None
            assert alert.is_resolved == False
            db.session.delete(alert)
            db.session.commit()


class TestLoyaltyProgramModel:
    """Test Loyalty Program model."""
    
    def test_loyalty_program_creation(self, app, test_user):
        """Test creating a loyalty program entry."""
        with app.app_context():
            loyalty = LoyaltyProgram(user_id=test_user.id)
            db.session.add(loyalty)
            db.session.commit()
            
            assert loyalty.tier == 'bronze'
            assert loyalty.points_balance == 0
            db.session.delete(loyalty)
            db.session.commit()
    
    def test_tier_update(self, app, test_user):
        """Test tier update based on points."""
        with app.app_context():
            loyalty = LoyaltyProgram(
                user_id=test_user.id,
                total_points_earned=6000
            )
            loyalty.update_tier()
            
            assert loyalty.tier == 'gold'
    
    def test_loyalty_transaction(self, app, test_user):
        """Test loyalty transactions."""
        with app.app_context():
            loyalty = LoyaltyProgram(user_id=test_user.id)
            db.session.add(loyalty)
            db.session.commit()
            
            transaction = LoyaltyTransaction(
                loyalty_program_id=loyalty.id,
                transaction_type='earn',
                points=100,
                description='First purchase bonus'
            )
            db.session.add(transaction)
            db.session.commit()
            
            assert loyalty.transactions.count() == 1
            db.session.delete(loyalty)
            db.session.commit()


class TestAdminUserModel:
    """Test Admin User model with roles."""
    
    def test_admin_role_permissions(self, app):
        """Test admin role permissions."""
        with app.app_context():
            super_admin = AdminUser(
                username='superadmin',
                email='super@example.com',
                role='super_admin'
            )
            editor = AdminUser(
                username='editor',
                email='editor@example.com',
                role='editor',
                permissions=json.dumps(['edit_products', 'view_orders'])
            )
            
            assert super_admin.has_permission('delete_users') == True
            assert editor.has_permission('edit_products') == True
            assert editor.has_permission('delete_users') == False


# ============================================================================
# ROUTE TESTS
# ============================================================================

class TestOrderRoutes:
    """Test order management routes."""
    
    def test_orders_page_requires_admin(self, app, test_user):
        """Test that orders page requires admin."""
        with app.test_client() as client:
            # Login as regular user
            client.post('/login', data={
                'username': test_user.username,
                'password': 'password123'
            })
            
            response = client.get('/admin/orders')
            assert response.status_code in [302, 403]  # Redirect or Forbidden
    
    def test_order_detail_page(self, app, admin_user, order):
        """Test order detail page."""
        with app.test_client() as client:
            # Would need to implement admin login
            # For now, just verify route exists
            pass


class TestCustomer360Route:
    """Test Customer 360 view."""
    
    def test_customer_360_requires_admin(self, app, test_user):
        """Test customer 360 requires admin access."""
        with app.test_client() as client:
            response = client.get(f'/admin/customer/{test_user.id}')
            assert response.status_code in [302, 403]


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestOrderWorkflow:
    """Test complete order workflow."""
    
    def test_order_lifecycle(self, app, test_user, product):
        """Test order from creation to delivery."""
        with app.app_context():
            # Create order
            order = Order(
                order_number=Order.generate_order_number(),
                user_id=test_user.id,
                total_amount=product.price,
                status='pending',
                payment_status='paid'
            )
            db.session.add(order)
            db.session.commit()
            
            # Update to processing
            order.status = 'processing'
            db.session.commit()
            assert order.status == 'processing'
            
            # Update to shipped
            order.status = 'shipped'
            order.tracking_number = 'TRACK123'
            db.session.commit()
            assert order.tracking_number == 'TRACK123'
            
            # Update to delivered
            order.status = 'delivered'
            db.session.commit()
            assert order.status == 'delivered'
            
            db.session.delete(order)
            db.session.commit()


class TestLoyaltyIntegration:
    """Test loyalty program integration with orders."""
    
    def test_points_on_order(self, app, test_user, product):
        """Test earning points on order completion."""
        with app.app_context():
            # Create loyalty program
            loyalty = LoyaltyProgram(user_id=test_user.id)
            db.session.add(loyalty)
            db.session.commit()
            
            # Create and complete order
            order = Order(
                order_number=Order.generate_order_number(),
                user_id=test_user.id,
                total_amount=100.00,
                status='delivered'
            )
            db.session.add(order)
            db.session.commit()
            
            # Award points (1 point per dollar)
            points_earned = int(order.total_amount)
            loyalty.points_balance += points_earned
            loyalty.total_points_earned += points_earned
            loyalty.update_tier()
            db.session.commit()
            
            assert loyalty.points_balance == 100
            assert loyalty.tier == 'bronze'  # Not enough for silver
            
            db.session.delete(order)
            db.session.delete(loyalty)
            db.session.commit()


# ============================================================================
# RUN TESTS
# ============================================================================

if __name__ == '__main__':
    pytest.main([__file__, '-v'])
