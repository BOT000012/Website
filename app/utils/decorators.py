"""
Utility decorators for the Luxe E-commerce application.
Provides reusable decorators for authentication, authorization, and rate limiting.
"""
from functools import wraps
from flask import session, redirect, url_for, flash, abort, request, jsonify
from flask_login import current_user


def admin_required(f):
    """
    Decorator to require admin authentication for a route.
    Checks if user is logged in as admin via session.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('admin_logged_in'):
            flash('Admin access required. Please log in.', 'error')
            return redirect(url_for('admin.login'))
        return f(*args, **kwargs)
    return decorated_function


def login_required_ajax(f):
    """
    Decorator that requires login, but returns JSON for AJAX requests.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'error': 'Authentication required'}), 401
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('main.login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function


def validate_json_request(*required_fields):
    """
    Decorator to validate that a request contains required JSON fields.
    Returns 400 error if any required field is missing.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            data = request.get_json()
            
            if not data:
                return jsonify({'error': 'Request body must be JSON'}), 400
            
            missing_fields = [field for field in required_fields if field not in data]
            
            if missing_fields:
                return jsonify({
                    'error': 'Missing required fields',
                    'missing': missing_fields
                }), 400
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def rate_limit(max_requests, window_seconds):
    """
    Simple in-memory rate limiter decorator.
    Note: For production, use Flask-Limiter with Redis backend.
    
    Args:
        max_requests: Maximum number of requests allowed
        window_seconds: Time window in seconds
    """
    from collections import defaultdict
    import time
    
    request_history = defaultdict(list)
    
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Get client identifier (IP or user ID)
            client_id = request.remote_addr
            if current_user.is_authenticated:
                client_id = f"user_{current_user.id}"
            
            current_time = time.time()
            window_start = current_time - window_seconds
            
            # Clean old requests
            request_history[client_id] = [
                req_time for req_time in request_history[client_id]
                if req_time > window_start
            ]
            
            # Check rate limit
            if len(request_history[client_id]) >= max_requests:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify({'error': 'Rate limit exceeded. Please try again later.'}), 429
                flash('Too many requests. Please slow down.', 'error')
                return redirect(request.referrer or url_for('main.home'))
            
            # Record this request
            request_history[client_id].append(current_time)
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def optional_login(f):
    """
    Decorator that makes login optional.
    If user is logged in, they get personalized content.
    If not, they get anonymous/generic content.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        return f(*args, **kwargs)
    return decorated_function


def csrf_exempt(f):
    """
    Decorator to exempt a route from CSRF protection.
    Use sparingly and only for API endpoints that need it.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Set a flag to skip CSRF check in before_request handler
        request._csrf_exempt = True
        return f(*args, **kwargs)
    return decorated_function
