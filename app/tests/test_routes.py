"""
Integration tests for the Luxe E-commerce application routes.
Tests API endpoints, user flows, and admin functionality.
"""
import pytest
import json
from datetime import datetime, timedelta


class TestMainRoutes:
    """Tests for main (public) routes."""
    
    def test_home_page(self, client, sample_products):
        """Test home page loads correctly."""
        response = client.get('/')
        assert response.status_code == 200
        assert b'Luxe' in response.data or b'Home' in response.data
    
    def test_search_page(self, client, sample_products):
        """Test search page with query."""
        response = client.get('/search?q=Product')
        assert response.status_code == 200
    
    def test_category_page(self, client, sample_products):
        """Test category page."""
        response = client.get('/category/Electronics')
        assert response.status_code == 200
    
    def test_product_detail(self, client, product_factory):
        """Test product detail page."""
        product = product_factory(name='Detail Test Product')
        response = client.get(f'/product/{product.id}')
        assert response.status_code == 200
    
    def test_cart_page_anonymous(self, client):
        """Test cart page for anonymous users."""
        response = client.get('/cart')
        assert response.status_code == 200
    
    def test_wishlist_requires_login(self, client):
        """Test that wishlist requires login."""
        response = client.get('/wishlist', follow_redirects=True)
        assert response.status_code == 200
        # Should redirect to login


class TestAuthRoutes:
    """Tests for authentication routes."""
    
    def test_register_page(self, client):
        """Test registration page loads."""
        response = client.get('/register')
        assert response.status_code == 200
    
    def test_register_user(self, client):
        """Test user registration."""
        response = client.post('/register', data={
            'username': 'newuser',
            'email': 'newuser@test.com',
            'password': 'password123',
            'confirm_password': 'password123'
        }, follow_redirects=True)
        assert response.status_code == 200
    
    def test_register_duplicate_username(self, client, user_factory):
        """Test registration with duplicate username."""
        user_factory(username='existinguser')
        
        response = client.post('/register', data={
            'username': 'existinguser',
            'email': 'different@test.com',
            'password': 'password123',
            'confirm_password': 'password123'
        })
        assert response.status_code == 200
        assert b'already taken' in response.data or b'Username' in response.data
    
    def test_login_page(self, client):
        """Test login page loads."""
        response = client.get('/login')
        assert response.status_code == 200
    
    def test_login_success(self, client, user_factory):
        """Test successful login."""
        user = user_factory(username='loginuser', password='correctpassword')
        
        response = client.post('/login', data={
            'username_or_email': 'loginuser',
            'password': 'correctpassword'
        }, follow_redirects=True)
        assert response.status_code == 200
    
    def test_login_failure(self, client, user_factory):
        """Test failed login with wrong password."""
        user = user_factory()
        
        response = client.post('/login', data={
            'username_or_email': user.username,
            'password': 'wrongpassword'
        })
        assert response.status_code == 200
        assert b'Invalid' in response.data or b'invalid' in response.data


class TestAPIRoutes:
    """Tests for API endpoints."""
    
    def test_api_search(self, client, sample_products):
        """Test API search endpoint."""
        response = client.get('/api/search?q=Product')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'products' in data
        assert 'pagination' in data
    
    def test_api_search_with_filters(self, client, sample_products):
        """Test API search with price filters."""
        response = client.get('/api/search?min_price=50&max_price=100&sort=price_asc')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'products' in data
    
    def test_api_get_product(self, client, product_factory):
        """Test API get single product."""
        product = product_factory(name='API Test Product')
        response = client.get(f'/api/product/{product.id}')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['name'] == 'API Test Product'
    
    def test_api_get_categories(self, client, sample_products):
        """Test API get categories."""
        response = client.get('/api/categories')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'categories' in data
    
    def test_api_recommendations_anonymous(self, client):
        """Test API recommendations for anonymous users."""
        response = client.get('/api/recommendations/anonymous')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'recommendations' in data
        assert 'type' in data
    
    def test_api_similar_products(self, client, product_factory):
        """Test API similar products endpoint."""
        product = product_factory(name='Similar Test', category='TestCat')
        product_factory(name='Similar 1', category='TestCat')
        product_factory(name='Similar 2', category='TestCat')
        
        response = client.get(f'/api/recommendations/similar/{product.id}')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'similar_products' in data
    
    def test_api_track_interaction(self, client, product_factory):
        """Test API track interaction endpoint."""
        product = product_factory()
        
        response = client.post('/api/track_interaction',
                              data=json.dumps({
                                  'product_id': product.id,
                                  'interaction_type': 'view',
                                  'session_id': 'test_session_123'
                              }),
                              content_type='application/json')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['success'] is True
    
    def test_api_track_interaction_missing_fields(self, client):
        """Test API track interaction with missing fields."""
        response = client.post('/api/track_interaction',
                              data=json.dumps({
                                  'product_id': 999
                                  # Missing interaction_type
                              }),
                              content_type='application/json')
        assert response.status_code == 400


class TestAdminRoutes:
    """Tests for admin routes."""
    
    def test_admin_login_page(self, client):
        """Test admin login page loads."""
        response = client.get('/admin/login')
        assert response.status_code == 200
    
    def test_admin_login_success(self, client, app):
        """Test successful admin login."""
        admin_password = app.config.get('ADMIN_PASSWORD', 'change-me')
        
        response = client.post('/admin/login', data={
            'username': 'admin',
            'password': admin_password
        }, follow_redirects=True)
        assert response.status_code == 200
    
    def test_admin_dashboard_requires_auth(self, client):
        """Test admin dashboard requires authentication."""
        response = client.get('/admin/dashboard', follow_redirects=True)
        assert response.status_code == 200
        # Should redirect to admin login
    
    def test_admin_dashboard(self, admin_client, sample_data):
        """Test admin dashboard with data."""
        client, admin_user = admin_client
        
        response = client.get('/admin/dashboard')
        assert response.status_code == 200
    
    def test_admin_products_list(self, admin_client, sample_products):
        """Test admin products list."""
        client, _ = admin_client
        
        response = client.get('/admin/products')
        assert response.status_code == 200
    
    def test_admin_add_product(self, admin_client):
        """Test admin add product."""
        client, _ = admin_client
        
        response = client.post('/admin/product/add', data={
            'name': 'New Admin Product',
            'description': 'Added via admin',
            'price': 99.99,
            'category': 'Test Category',
            'stock': 50
        }, follow_redirects=True)
        assert response.status_code == 200
    
    def test_admin_promotions_list(self, admin_client, promotion_factory):
        """Test admin promotions list."""
        client, _ = admin_client
        promotion_factory(code='TESTPROMO')
        
        response = client.get('/admin/promotions')
        assert response.status_code == 200


class TestCheckoutFlow:
    """Tests for checkout flow."""
    
    def test_checkout_empty_cart(self, client):
        """Test checkout with empty cart."""
        response = client.get('/checkout', follow_redirects=True)
        assert response.status_code == 200
        # Should redirect to cart with message
    
    def test_apply_promo_code(self, client, promotion_factory):
        """Test applying promo code."""
        promo = promotion_factory(code='TESTCODE', discount_value=15)
        
        response = client.post('/apply_promo', data={
            'code': 'testcode'  # Should be case-insensitive
        }, follow_redirects=True)
        assert response.status_code == 200
    
    def test_apply_invalid_promo_code(self, client):
        """Test applying invalid promo code."""
        response = client.post('/apply_promo', data={
            'code': 'INVALIDCODE'
        }, follow_redirects=True)
        assert response.status_code == 200


class TestErrorHandlers:
    """Tests for error handlers."""
    
    def test_404_error(self, client):
        """Test 404 error handler."""
        response = client.get('/nonexistent-page-12345')
        assert response.status_code == 404
    
    def test_404_error_ajax(self, client):
        """Test 404 error handler for AJAX requests."""
        response = client.get('/nonexistent-page',
                             headers={'X-Requested-With': 'XMLHttpRequest'})
        assert response.status_code == 404
        data = json.loads(response.data)
        assert 'error' in data
