"""
New admin features blueprint: Orders, Customer 360, Inventory, Support
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app, Response, jsonify
from flask_login import login_required, current_user
from datetime import datetime
import json
import csv
from io import StringIO

from .models import (
    db, User, Product, Order, OrderItem, Review, CartItem, WishlistItem,
    SupportTicket, TicketMessage, InventoryAlert, Supplier, Banner, BlogPost,
    EmailTemplate, AuditLog, AdminUser, LoyaltyProgram, LoyaltyTransaction,
    UserInteraction
)

admin_new = Blueprint('admin_new', __name__, url_prefix='/admin')


@admin_new.route('/orders')
@login_required
def orders_management():
    """Order management page with filters and export."""
    from .models import Order as OrderModel
    if not current_user.is_admin:
        flash('Access denied.', 'danger')
        return redirect(url_for('admin.dashboard'))
    
    status = request.args.get('status', '')
    payment_status = request.args.get('payment_status', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    search = request.args.get('search', '')
    export_format = request.args.get('export', '')
    page = request.args.get('page', 1, type=int)
    
    query = Order.query
    if status:
        query = query.filter(Order.status == status)
    if payment_status:
        query = query.filter(Order.payment_status == payment_status)
    if date_from:
        query = query.filter(Order.created_at >= datetime.strptime(date_from, '%Y-%m-%d'))
    if date_to:
        query = query.filter(Order.created_at <= datetime.strptime(date_to, '%Y-%m-%d'))
    if search:
        query = query.join(User).filter(
            db.or_(
                Order.order_number.ilike(f'%{search}%'),
                User.username.ilike(f'%{search}%'),
                User.email.ilike(f'%{search}%')
            )
        )
    
    query = query.order_by(Order.created_at.desc())
    
    if export_format in ['csv', 'pdf']:
        orders_data = query.all()
        if export_format == 'csv':
            return _export_orders_csv(orders_data)
        return _export_orders_csv(orders_data)
    
    pagination = query.paginate(page=page, per_page=20, error_out=False)
    orders = pagination.items
    
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    stats = {
        'pending': Order.query.filter(Order.status == 'pending').count(),
        'completed_today': Order.query.filter(Order.status == 'delivered', Order.created_at >= today_start).count(),
        'revenue_month': db.session.query(db.func.sum(Order.total_amount)).filter(Order.status.in_(['delivered', 'shipped']), Order.created_at >= month_start).scalar() or 0,
        'avg_order_value': db.session.query(db.func.avg(Order.total_amount)).filter(Order.status == 'delivered').scalar() or 0
    }
    
    filters = {k: v for k, v in request.args.items() if k not in ['page', 'export']}
    return render_template('admin/admin_orders.html', orders=orders, pagination=pagination, stats=stats, filters=filters)


def _export_orders_csv(orders):
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['Order #', 'Customer', 'Email', 'Date', 'Total', 'Status', 'Payment Status', 'Items'])
    for order in orders:
        writer.writerow([order.order_number, order.user.username, order.user.email, order.created_at.strftime('%Y-%m-%d %H:%M'), f"{order.total_amount:.2f}", order.status, order.payment_status, order.items.count()])
    output.seek(0)
    return Response(output.getvalue(), mimetype='text/csv', headers={'Content-Disposition': f'attachment;filename=orders_{datetime.utcnow().strftime("%Y%m%d")}.csv'})


@admin_new.route('/orders/<int:order_id>')
@login_required
def order_detail_view(order_id):
    if not current_user.is_admin:
        abort(403)
    order = Order.query.get_or_404(order_id)
    customer_stats = {
        'total_orders': Order.query.filter_by(user_id=order.user_id).count(),
        'lifetime_value': db.session.query(db.func.sum(Order.total_amount)).filter_by(user_id=order.user_id, status='delivered').scalar() or 0,
        'avg_order_value': db.session.query(db.func.avg(Order.total_amount)).filter_by(user_id=order.user_id, status='delivered').scalar() or 0,
        'loyalty_points': LoyaltyProgram.query.filter_by(user_id=order.user_id).first().points_balance if LoyaltyProgram.query.filter_by(user_id=order.user_id).first() else 0
    }
    return render_template('admin/admin_order_detail.html', order=order, customer_stats=customer_stats)


@admin_new.route('/orders/<int:order_id>/update-status', methods=['POST'])
@login_required
def update_order_status(order_id):
    if not current_user.is_admin:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    order = Order.query.get_or_404(order_id)
    data = request.get_json()
    if 'status' in data:
        order.status = data['status']
    if 'tracking_number' in data:
        order.tracking_number = data['tracking_number']
    if 'notes' in data:
        order.notes = data['notes']
    order.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True})


@admin_new.route('/orders/<int:order_id>/refund', methods=['POST'])
@login_required
def process_refund(order_id):
    if not current_user.is_admin:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    order = Order.query.get_or_404(order_id)
    order.payment_status = 'refunded'
    order.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True})


@admin_new.route('/customer/<int:user_id>')
@login_required
def customer_360(user_id):
    if not current_user.is_admin:
        abort(403)
    customer = User.query.get_or_404(user_id)
    stats = {
        'total_orders': Order.query.filter_by(user_id=user_id).count(),
        'lifetime_value': db.session.query(db.func.sum(Order.total_amount)).filter_by(user_id=user_id, status='delivered').scalar() or 0,
        'avg_order_value': db.session.query(db.func.avg(Order.total_amount)).filter_by(user_id=user_id, status='delivered').scalar() or 0,
        'loyalty_points': 0
    }
    loyalty_program = LoyaltyProgram.query.filter_by(user_id=user_id).first()
    if loyalty_program:
        stats['loyalty_points'] = loyalty_program.points_balance
    orders = Order.query.filter_by(user_id=user_id).order_by(Order.created_at.desc()).limit(10).all()
    recently_viewed = UserInteraction.query.filter_by(user_id=user_id, interaction_type='view').order_by(UserInteraction.timestamp.desc()).limit(5).all()
    wishlist_items = WishlistItem.query.filter_by(user_id=user_id).all()
    cart_items = CartItem.query.filter_by(user_id=user_id).all()
    cart_total = sum(item.product.price * item.quantity for item in cart_items)
    reviews = Review.query.filter_by(user_id=user_id).order_by(Review.created_at.desc()).all()
    tickets = SupportTicket.query.filter_by(user_id=user_id).order_by(SupportTicket.created_at.desc()).all()
    loyalty_transactions = []
    if loyalty_program:
        loyalty_transactions = LoyaltyTransaction.query.filter_by(loyalty_program_id=loyalty_program.id).order_by(LoyaltyTransaction.created_at.desc()).limit(10).all()
    preferred_categories = [p.category for p in Product.query.join(OrderItem).join(Order).filter(Order.user_id == user_id).group_by(Product.category).order_by(db.func.count(Product.id).desc()).limit(3).all()]
    purchase_frequency = 'Regular' if stats['total_orders'] > 5 else 'Occasional' if stats['total_orders'] > 1 else 'New'
    return render_template('admin/admin_customer_360.html', customer=customer, stats=stats, orders=orders, recently_viewed=recently_viewed, wishlist_items=wishlist_items, cart_items=cart_items, cart_total=cart_total, reviews=reviews, tickets=tickets, loyalty_program=loyalty_program, loyalty_transactions=loyalty_transactions, preferred_categories=preferred_categories, purchase_frequency=purchase_frequency)
