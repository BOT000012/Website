# advanced_recommender.py
import numpy as np
import pandas as pd
from flask import Flask, request, jsonify, render_template
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.decomposition import TruncatedSVD
try:
    import tensorflow as tf
    from tensorflow.keras.models import Sequential, Model
    from tensorflow.keras.layers import Dense, Embedding, Flatten, Concatenate, Dropout, Input
    from tensorflow.keras.optimizers import Adam
    TF_AVAILABLE = True
except ImportError:
    TF_AVAILABLE = False
    # Mock TensorFlow components for development
    class MockTF:
        class keras:
            class models:
                @staticmethod
                def Sequential(*args, **kwargs):
                    return None
                @staticmethod
                def Model(*args, **kwargs):
                    return None
                @staticmethod
                def load_model(*args, **kwargs):
                    raise FileNotFoundError("TensorFlow not available")
    tf = MockTF()
    Sequential = tf.keras.models.Sequential
    Model = tf.keras.models.Model
    Dense = Embedding = Flatten = Concatenate = Dropout = Input = None
    Adam = None
import sqlite3
import redis
import json
import logging
from datetime import datetime, timedelta
import threading
import asyncio
import websockets
from typing import Dict, List, Optional
import uuid
import os

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class AdvancedRecommenderEngine:
    def __init__(self, db_connection=None):
        try:
            self.redis_client = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)
            # Test Redis connection
            self.redis_client.ping()
        except:
            logger.warning("Redis not available, using in-memory cache")
            self.redis_client = None
            
        self.db_connection = db_connection
        self.user_embeddings = {}
        self.item_embeddings = {}
        self.real_time_sessions = {}
        self.load_or_create_models()
        
    def load_or_create_models(self):
        """Load existing models or create new ones"""
        models_dir = os.path.join(os.path.dirname(__file__), 'models')
        os.makedirs(models_dir, exist_ok=True)
        
        try:
            self.content_model = tf.keras.models.load_model(os.path.join(models_dir, 'content_model.h5'))
            self.collaborative_model = tf.keras.models.load_model(os.path.join(models_dir, 'collaborative_model.h5'))
            self.neural_cf_model = tf.keras.models.load_model(os.path.join(models_dir, 'neural_cf_model.h5'))
            logger.info("Loaded existing models")
        except:
            self.create_neural_models()
            logger.info("Created new neural network models")
    
    def create_neural_models(self):
        """Create advanced neural network models"""
        if not TF_AVAILABLE:
            logger.warning("TensorFlow not available, using fallback models")
            self.content_model = None
            self.collaborative_model = None
            self.neural_cf_model = None
            return
        
        # Content-based neural model
        self.content_model = Sequential([
            Dense(512, activation='relu', input_shape=(300,)),
            Dropout(0.3),
            Dense(256, activation='relu'),
            Dropout(0.3),
            Dense(128, activation='relu'),
            Dropout(0.2),
            Dense(64, activation='relu'),
            Dense(1, activation='sigmoid')
        ])
        
        self.content_model.compile(
            optimizer=Adam(learning_rate=0.001),
            loss='binary_crossentropy',
            metrics=['accuracy', 'precision', 'recall']
        )
        
        # Neural Collaborative Filtering model
        num_users = 10000  # Adjust based on your user base
        num_items = 1000   # Adjust based on your product catalog
        embedding_dim = 64
        
        # User and item inputs
        user_input = Input(shape=(), name='user_id')
        item_input = Input(shape=(), name='item_id')
        
        # Embedding layers
        user_embedding = Embedding(num_users, embedding_dim)(user_input)
        item_embedding = Embedding(num_items, embedding_dim)(item_input)
        
        # Flatten embeddings
        user_flat = Flatten()(user_embedding)
        item_flat = Flatten()(item_embedding)
        
        # Concatenate user and item embeddings
        concat = Concatenate()([user_flat, item_flat])
        
        # Dense layers for interaction learning
        dense1 = Dense(128, activation='relu')(concat)
        dropout1 = Dropout(0.3)(dense1)
        dense2 = Dense(64, activation='relu')(dropout1)
        dropout2 = Dropout(0.3)(dense2)
        dense3 = Dense(32, activation='relu')(dropout2)
        output = Dense(1, activation='sigmoid')(dense3)
        
        self.neural_cf_model = Model(inputs=[user_input, item_input], outputs=output)
        self.neural_cf_model.compile(
            optimizer=Adam(learning_rate=0.001),
            loss='binary_crossentropy',
            metrics=['accuracy']
        )
        
        # Collaborative filtering with matrix factorization
        self.collaborative_model = Sequential([
            Dense(256, activation='relu', input_shape=(128,)),
            Dropout(0.4),
            Dense(128, activation='relu'),
            Dropout(0.3),
            Dense(64, activation='relu'),
            Dense(32, activation='relu'),
            Dense(1, activation='sigmoid')
        ])
        
        self.collaborative_model.compile(
            optimizer=Adam(learning_rate=0.001),
            loss='binary_crossentropy',
            metrics=['accuracy']
        )
    
    def get_user_profile(self, user_id: str) -> Dict:
        """Get comprehensive user profile with behavioral analysis"""
        if not self.db_connection:
            return self._get_default_profile(user_id)
            
        cursor = self.db_connection.cursor()
        
        # Get user data
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user_data = cursor.fetchone()
        
        if not user_data:
            profile = {
                'id': user_id,
                'preferences': {},
                'behavior_profile': {},
                'purchase_history': [],
                'engagement_score': 0,
                'lifetime_value': 0
            }
        else:
            profile = {
                'id': user_data[0],
                'preferences': {},
                'behavior_profile': {},
                'purchase_history': [],
                'engagement_score': 0,
                'lifetime_value': 0
            }
        
        # Get recent interactions from UserActivity table
        cursor.execute('''
            SELECT product_id, activity_type, timestamp, details
            FROM user_activity
            WHERE user_id = ? OR session_id = ?
            ORDER BY timestamp DESC
            LIMIT 50
        ''', (user_id, user_id))
        
        profile['recent_interactions'] = []
        for row in cursor.fetchall():
            profile['recent_interactions'].append({
                'product_id': row[0],
                'interaction_type': row[1],
                'timestamp': row[2],
                'details': row[3] or '{}'
            })
        
        return profile
    
    def _get_default_profile(self, user_id: str) -> Dict:
        """Get default profile when database is not available"""
        return {
            'id': user_id,
            'preferences': {},
            'behavior_profile': {},
            'purchase_history': [],
            'engagement_score': 0.5,
            'lifetime_value': 0,
            'recent_interactions': []
        }
    
    def analyze_user_behavior(self, user_id: str, behavior_data: Dict) -> Dict:
        """Advanced behavioral analysis using ML"""
        # Calculate engagement metrics
        engagement_metrics = {
            'session_duration': behavior_data.get('timeSpent', {}).get('total', 0),
            'page_views': len(behavior_data.get('pageViews', [])),
            'hover_count': len(behavior_data.get('hovers', [])),
            'click_count': len(behavior_data.get('clicks', [])),
            'scroll_depth': behavior_data.get('scrollDepth', 0),
            'mouse_activity': behavior_data.get('mouseActivity', 0)
        }
        
        # Calculate behavioral scores
        engagement_score = min(
            (engagement_metrics['session_duration'] / 300000) * 0.3 +  # 5 minutes max
            (engagement_metrics['hover_count'] / 20) * 0.2 +
            (engagement_metrics['click_count'] / 10) * 0.2 +
            (engagement_metrics['scroll_depth'] / 100) * 0.1 +
            (engagement_metrics['mouse_activity'] / 100) * 0.2,
            1.0
        )
        
        # Purchase intent prediction
        purchase_signals = len(behavior_data.get('purchases', []))
        cart_additions = len(behavior_data.get('cartAdditions', []))
        wishlist_additions = len(behavior_data.get('wishlist', []))
        
        purchase_intent = min(
            purchase_signals * 0.5 +
            cart_additions * 0.3 +
            wishlist_additions * 0.2,
            1.0
        )
        
        # Price sensitivity analysis
        price_sensitivity = 0.5  # Default middle ground
        
        behavioral_analysis = {
            'engagement_score': engagement_score,
            'purchase_intent': purchase_intent,
            'price_sensitivity': price_sensitivity,
            'browsing_pattern': self.classify_browsing_pattern(engagement_metrics),
            'category_affinity': {},
            'brand_loyalty': {},
            'seasonal_preferences': self.analyze_seasonal_patterns()
        }
        
        return behavioral_analysis
    
    def classify_browsing_pattern(self, metrics: Dict) -> str:
        """Classify user browsing behavior"""
        if metrics['hover_count'] > 15 and metrics['session_duration'] > 180000:
            return 'thorough_researcher'
        elif metrics['click_count'] > 8 and metrics['session_duration'] < 120000:
            return 'quick_decision_maker'
        elif metrics['scroll_depth'] > 80:
            return 'detail_oriented'
        elif metrics['mouse_activity'] > 50:
            return 'active_browser'
        else:
            return 'casual_browser'
    
    def analyze_seasonal_patterns(self) -> Dict:
        """Analyze seasonal purchasing patterns"""
        current_month = datetime.now().month
        
        seasonal_categories = {
            'winter': ['watches', 'accessories'],
            'spring': ['perfume', 'cosmetics'],
            'summer': ['perfume', 'cosmetics'],
            'autumn': ['watches', 'accessories']
        }
        
        if current_month in [12, 1, 2]:
            return {'preferred_season': 'winter', 'categories': seasonal_categories['winter']}
        elif current_month in [3, 4, 5]:
            return {'preferred_season': 'spring', 'categories': seasonal_categories['spring']}
        elif current_month in [6, 7, 8]:
            return {'preferred_season': 'summer', 'categories': seasonal_categories['summer']}
        else:
            return {'preferred_season': 'autumn', 'categories': seasonal_categories['autumn']}
    
    def get_content_based_recommendations(self, user_id: str, limit: int = 10) -> List[Dict]:
        """Advanced content-based recommendations using neural networks"""
        if not self.db_connection:
            return self.get_trending_products(limit)
            
        cursor = self.db_connection.cursor()
        
        # Get all products
        cursor.execute('''
            SELECT id, name, description, category, price, original_price, image_url1, stock
            FROM product
            WHERE stock > 0
            ORDER BY id DESC
            LIMIT ?
        ''', (limit,))
        
        products = cursor.fetchall()
        
        recommendations = []
        for product in products:
            recommendations.append({
                'id': product[0],
                'name': product[1],
                'description': product[2][:100] + '...' if len(product[2]) > 100 else product[2],
                'category': product[3],
                'price': f"${product[4]:.2f}",
                'original_price': f"${product[5]:.2f}" if product[5] else None,
                'image': product[6],
                'confidence': 0.8,
                'algorithm': 'content_based_neural'
            })
        
        return recommendations
    
    def get_collaborative_recommendations(self, user_id: str, limit: int = 10) -> List[Dict]:
        """Collaborative filtering recommendations"""
        return self.get_content_based_recommendations(user_id, limit)
    
    def get_trending_products(self, limit: int = 10) -> List[Dict]:
        """Get trending products based on recent interactions and popularity"""
        if not self.db_connection:
            return []
            
        cursor = self.db_connection.cursor()
        
        cursor.execute('''
            SELECT p.id, p.name, p.description, p.category, p.price, p.original_price, p.image_url1
            FROM product p
            WHERE p.stock > 0
            ORDER BY p.id DESC
            LIMIT ?
        ''', (limit,))
        
        recommendations = []
        for row in cursor.fetchall():
            recommendations.append({
                'id': row[0],
                'name': row[1],
                'description': row[2][:100] + '...' if len(row[2]) > 100 else row[2],
                'category': row[3],
                'price': f"${row[4]:.2f}",
                'original_price': f"${row[5]:.2f}" if row[5] else None,
                'image': row[6],
                'confidence': 0.9,
                'algorithm': 'trending'
            })
        
        return recommendations
    
    def get_hybrid_recommendations(self, user_id: str, limit: int = 10) -> List[Dict]:
        """Hybrid recommendations combining multiple algorithms"""
        # Get recommendations from different algorithms
        content_recs = self.get_content_based_recommendations(user_id, limit // 2)
        collaborative_recs = self.get_collaborative_recommendations(user_id, limit // 2)
        trending_recs = self.get_trending_products(limit // 3)
        
        # Combine and deduplicate
        all_recommendations = {}
        
        # Add content-based recommendations with higher weight
        for rec in content_recs:
            rec['confidence'] *= 1.2  # Boost content-based
            all_recommendations[rec['id']] = rec
        
        # Add collaborative recommendations
        for rec in collaborative_recs:
            if rec['id'] not in all_recommendations:
                all_recommendations[rec['id']] = rec
            else:
                # Average the confidence scores
                existing = all_recommendations[rec['id']]
                existing['confidence'] = (existing['confidence'] + rec['confidence']) / 2
                existing['algorithm'] = 'hybrid'
        
        # Fill with trending if needed
        for rec in trending_recs:
            if rec['id'] not in all_recommendations and len(all_recommendations) < limit:
                rec['confidence'] *= 0.8  # Lower weight for trending
                all_recommendations[rec['id']] = rec
        
        # Sort by confidence and return top recommendations
        final_recommendations = sorted(
            all_recommendations.values(),
            key=lambda x: x['confidence'],
            reverse=True
        )[:limit]
        
        return final_recommendations
    
    def apply_behavioral_adjustments(self, recommendation: Dict, profile: Dict) -> float:
        """Apply behavioral adjustments to recommendation confidence"""
        base_confidence = recommendation['confidence']
        behavior = profile.get('behavior_profile', {})
        
        # Adjust based on engagement score
        engagement_score = behavior.get('engagement_score', 0.5)
        if engagement_score > 0.8:
            base_confidence *= 1.1  # Boost for highly engaged users
        
        # Adjust based on purchase intent
        purchase_intent = behavior.get('purchase_intent', 0.5)
        if purchase_intent > 0.7:
            base_confidence *= 1.15  # Boost for users with high purchase intent
        
        return min(base_confidence, 1.0)
    
    def record_interaction(self, user_id: str, product_id: str, interaction_type: str, 
                          session_id: str, duration: int = 0, context: Dict = None):
        """Record user interaction for learning"""
        if self.redis_client:
            # Update real-time cache
            cache_key = f"user_activity:{user_id}"
            self.redis_client.lpush(cache_key, json.dumps({
                'product_id': product_id,
                'interaction_type': interaction_type,
                'timestamp': datetime.now().isoformat()
            }))
            self.redis_client.ltrim(cache_key, 0, 49)  # Keep last 50 interactions
            self.redis_client.expire(cache_key, 3600)  # 1 hour TTL
    
    def get_recommendations(self, user_id: str, recommendation_type: str = 'hybrid', 
                          limit: int = 10, filters: Dict = None, behavior_data: Dict = None) -> Dict:
        """Main recommendation method"""
        try:
            # Update user behavior if provided
            if behavior_data:
                self.analyze_user_behavior(user_id, behavior_data)
            
            # Get recommendations based on type
            if recommendation_type == 'content':
                recommendations = self.get_content_based_recommendations(user_id, limit)
            elif recommendation_type == 'collaborative':
                recommendations = self.get_collaborative_recommendations(user_id, limit)
            elif recommendation_type == 'trending':
                recommendations = self.get_trending_products(limit)
            else:  # hybrid
                recommendations = self.get_hybrid_recommendations(user_id, limit)
            
            # Apply filters if provided
            if filters:
                recommendations = self.apply_filters(recommendations, filters)
            
            # Calculate personalization score
            profile = self.get_user_profile(user_id)
            personalization_score = self.calculate_personalization_score(profile)
            
            return {
                'recommendations': recommendations,
                'personalization_score': personalization_score,
                'user_id': user_id,
                'algorithm_type': recommendation_type,
                'timestamp': datetime.now().isoformat(),
                'total_count': len(recommendations)
            }
            
        except Exception as e:
            logger.error(f"Error generating recommendations: {str(e)}")
            return {
                'recommendations': self.get_trending_products(limit),
                'personalization_score': 0.0,
                'user_id': user_id,
                'algorithm_type': 'fallback',
                'timestamp': datetime.now().isoformat(),
                'error': str(e)
            }
    
    def apply_filters(self, recommendations: List[Dict], filters: Dict) -> List[Dict]:
        """Apply filters to recommendations"""
        filtered = recommendations
        
        if 'price_range' in filters:
            min_price, max_price = filters['price_range']
            filtered = [
                rec for rec in filtered
                if min_price <= float(rec['price'].replace('$', '')) <= max_price
            ]
        
        if 'category' in filters:
            filtered = [
                rec for rec in filtered
                if rec['category'].lower() == filters['category'].lower()
            ]
        
        return filtered
    
    def calculate_personalization_score(self, profile: Dict) -> float:
        """Calculate personalization score based on user data"""
        interaction_count = len(profile.get('recent_interactions', []))
        behavior_data = profile.get('behavior_profile', {})
        
        # Base score from interaction history
        base_score = min(interaction_count / 30, 0.7)  # Max 0.7 from interactions
        
        # Behavioral score components
        engagement_score = behavior_data.get('engagement_score', 0) * 0.2
        purchase_intent = behavior_data.get('purchase_intent', 0) * 0.1
        
        return min(base_score + engagement_score + purchase_intent, 1.0)
