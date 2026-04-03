"""
API routes blueprint for the Luxe E-commerce application.
Provides RESTful API endpoints for recommendations, search, and other services.
"""
from flask import Blueprint, jsonify, request, current_app
from flask_login import current_user
from datetime import datetime
import json

from .models import db, Product, UserInteraction, User, Review
from ..utils.decorators import admin_required

api = Blueprint('api', __name__)


@api.route('/recommendations/<int:user_id>', methods=['GET'])
def get_recommendations(user_id):
    """
    Get personalized product recommendations for a user.
    Returns products based on user's interaction history.
    """
    limit = request.args.get('limit', 10, type=int)
    
    # Get user's interaction history
    interactions = UserInteraction.query.filter_by(user_id=user_id).order_by(
        UserInteraction.timestamp.desc()
    ).limit(50).all()
    
    if not interactions:
        # Fallback to popular products
        products = Product.query.order_by(Product.rating.desc(), Product.review_count.desc()).limit(limit).all()
        return jsonify({
            'recommendations': [{'id': p.id, 'name': p.name, 'price': p.price, 
                                'image_url': p.image_url, 'rating': p.rating} 
                               for p in products],
            'type': 'popular'
        })
    
    # Get categories user interacted with most
    product_ids = [i.product_id for i in interactions]
    viewed_products = Product.query.filter(Product.id.in_(product_ids)).all()
    category_counts = {}
    for product in viewed_products:
        category_counts[product.category] = category_counts.get(product.category, 0) + 1
    
    # Get top categories
    top_categories = sorted(category_counts.items(), key=lambda x: x[1], reverse=True)[:3]
    
    # Get products from those categories, excluding already viewed
    recommended = Product.query.filter(
        Product.category.in_([cat[0] for cat in top_categories]),
        ~Product.id.in_(product_ids)
    ).order_by(Product.rating.desc()).limit(limit).all()
    
    # If not enough, fill with highly rated products
    if len(recommended) < limit:
        remaining = limit - len(recommended)
        others = Product.query.filter(
            ~Product.id.in_(product_ids + [p.id for p in recommended])
        ).order_by(Product.rating.desc()).limit(remaining).all()
        recommended.extend(others)
    
    return jsonify({
        'recommendations': [{'id': p.id, 'name': p.name, 'price': p.price,
                            'image_url': p.image_url, 'rating': p.rating,
                            'category': p.category}
                           for p in recommended],
        'type': 'personalized',
        'based_on_categories': [cat[0] for cat in top_categories]
    })


@api.route('/recommendations/anonymous', methods=['GET'])
def get_anonymous_recommendations():
    """Get recommendations for anonymous users based on session."""
    session_id = request.args.get('session_id', '')
    limit = request.args.get('limit', 10, type=int)
    
    if not session_id:
        # Return featured products
        products = Product.query.filter_by(is_featured=True).limit(limit).all()
        return jsonify({
            'recommendations': [{'id': p.id, 'name': p.name, 'price': p.price,
                                'image_url': p.image_url}
                               for p in products],
            'type': 'featured'
        })
    
    # Get session interactions
    interactions = UserInteraction.query.filter_by(session_id=session_id).order_by(
        UserInteraction.timestamp.desc()
    ).limit(20).all()
    
    if not interactions:
        products = Product.query.filter_by(is_new=True).limit(limit).all()
        return jsonify({
            'recommendations': [{'id': p.id, 'name': p.name, 'price': p.price,
                                'image_url': p.image_url}
                               for p in products],
            'type': 'new_arrivals'
        })
    
    # Similar logic as authenticated users
    product_ids = [i.product_id for i in interactions]
    viewed_products = Product.query.filter(Product.id.in_(product_ids)).all()
    category_counts = {}
    for product in viewed_products:
        category_counts[product.category] = category_counts.get(product.category, 0) + 1
    
    top_categories = sorted(category_counts.items(), key=lambda x: x[1], reverse=True)[:2]
    
    recommended = Product.query.filter(
        Product.category.in_([cat[0] for cat in top_categories]),
        ~Product.id.in_(product_ids)
    ).order_by(Product.rating.desc()).limit(limit).all()
    
    return jsonify({
        'recommendations': [{'id': p.id, 'name': p.name, 'price': p.price,
                            'image_url': p.image_url}
                           for p in recommended],
        'type': 'session_based'
    })


@api.route('/recommendations/similar/<int:product_id>', methods=['GET'])
def get_similar_products(product_id):
    """Get products similar to the given product."""
    limit = request.args.get('limit', 6, type=int)
    
    product = Product.query.get_or_404(product_id)
    
    # Find products in same category, excluding current product
    similar = Product.query.filter(
        Product.category == product.category,
        Product.id != product_id
    ).order_by(Product.rating.desc()).limit(limit).all()
    
    return jsonify({
        'similar_products': [{'id': p.id, 'name': p.name, 'price': p.price,
                             'image_url': p.image_url, 'rating': p.rating}
                            for p in similar],
        'category': product.category
    })


@api.route('/track_interaction', methods=['POST'])
def track_interaction():
    """Track user interaction with a product."""
    data = request.get_json()
    
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    
    user_id = data.get('user_id')
    session_id = data.get('session_id')
    product_id = data.get('product_id')
    interaction_type = data.get('interaction_type')  # view, click, add_to_cart, purchase, wishlist
    details = data.get('details', {})
    
    if not product_id or not interaction_type:
        return jsonify({'error': 'product_id and interaction_type are required'}), 400
    
    # Verify product exists
    product = Product.query.get(product_id)
    if not product:
        return jsonify({'error': 'Product not found'}), 404
    
    # Create interaction record
    interaction = UserInteraction(
        user_id=user_id,
        session_id=session_id,
        product_id=product_id,
        interaction_type=interaction_type,
        details=json.dumps(details) if isinstance(details, dict) else str(details)
    )
    
    db.session.add(interaction)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Interaction tracked'})


@api.route('/search', methods=['GET'])
def search():
    """
    Search products by query and optional filters.
    Supports pagination and sorting.
    """
    query = request.args.get('q', '').strip()
    category = request.args.get('category', '')
    min_price = request.args.get('min_price', type=float)
    max_price = request.args.get('max_price', type=float)
    sort_by = request.args.get('sort', 'relevance')  # relevance, price_asc, price_desc, rating
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    
    results = Product.query
    
    # Apply filters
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
    
    if min_price is not None:
        results = results.filter(Product.price >= min_price)
    
    if max_price is not None:
        results = results.filter(Product.price <= max_price)
    
    # Apply sorting
    if sort_by == 'price_asc':
        results = results.order_by(Product.price.asc())
    elif sort_by == 'price_desc':
        results = results.order_by(Product.price.desc())
    elif sort_by == 'rating':
        results = results.order_by(Product.rating.desc(), Product.review_count.desc())
    else:
        # Default: relevance (for now, order by rating and review count)
        results = results.order_by(Product.rating.desc(), Product.review_count.desc())
    
    # Paginate
    paginated = results.paginate(page=page, per_page=per_page, error_out=False)
    
    return jsonify({
        'products': [{
            'id': p.id,
            'name': p.name,
            'description': p.description[:200] if p.description else '',
            'price': p.price,
            'original_price': p.original_price,
            'category': p.category,
            'image_url': p.image_url,
            'rating': p.rating,
            'review_count': p.review_count,
            'stock': p.stock,
            'is_new': p.is_new,
            'discount_percentage': p.discount_percentage
        } for p in paginated.items],
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': paginated.total,
            'pages': paginated.pages,
            'has_next': paginated.has_next,
            'has_prev': paginated.has_prev
        },
        'filters_applied': {
            'query': query,
            'category': category,
            'min_price': min_price,
            'max_price': max_price,
            'sort_by': sort_by
        }
    })


@api.route('/product/<int:product_id>', methods=['GET'])
def get_product(product_id):
    """Get detailed product information."""
    product = Product.query.get_or_404(product_id)
    
    reviews = Review.query.filter_by(product_id=product_id, is_approved=True).all()
    
    return jsonify({
        'id': product.id,
        'name': product.name,
        'description': product.description,
        'price': product.price,
        'original_price': product.original_price,
        'category': product.category,
        'image_url': product.image_url,
        'images': product.image_list,
        'stock': product.stock,
        'rating': product.rating,
        'review_count': product.review_count,
        'is_new': product.is_new,
        'is_featured': product.is_featured,
        'seo_description': product.seo_description,
        'reviews': [{
            'id': r.id,
            'user_id': r.user_id,
            'rating': r.rating,
            'comment': r.comment,
            'created_at': r.created_at.isoformat()
        } for r in reviews],
        'discount_percentage': product.discount_percentage
    })


@api.route('/categories', methods=['GET'])
def get_categories():
    """Get all unique product categories."""
    categories = db.session.query(Product.category).distinct().all()
    category_list = [c[0] for c in categories if c[0]]
    
    # Get product count per category
    category_counts = db.session.query(
        Product.category,
        db.func.count(Product.id)
    ).group_by(Product.category).all()
    
    return jsonify({
        'categories': [{
            'name': cat,
            'count': count
        } for cat, count in category_counts if cat]
    })


@api.route('/stats', methods=['GET'])
@admin_required
def get_stats():
    """Get platform statistics (admin only)."""
    from .models import Order, User
    
    total_products = Product.query.count()
    total_orders = Order.query.count()
    total_users = User.query.filter_by(is_admin=False).count()
    total_revenue = db.session.query(db.func.sum(Order.total_amount)).filter(
        Order.payment_status == 'paid'
    ).scalar() or 0
    
    # Recent orders count
    recent_orders = Order.query.filter(
        Order.created_at >= datetime.utcnow().replace(hour=0, minute=0, second=0)
    ).count()
    
    return jsonify({
        'total_products': total_products,
        'total_orders': total_orders,
        'total_users': total_users,
        'total_revenue': total_revenue,
        'orders_today': recent_orders
    })
