#!/usr/bin/env python3
"""
Database migration script to fix promotion table issues
"""

import os
import sys
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import app, db

def fix_database():
    """Fix database schema issues"""
    with app.app_context():
        print("Fixing database schema...")
        
        # Drop and recreate all tables
        db.drop_all()
        print("Dropped all tables")
        
        # Create all tables with the updated schema
        db.create_all()
        print("Created all tables with updated schema")
        
        # Add sample data if needed
        from app import add_sample_products
        add_sample_products()
        print("Added sample products")
        
        print("Database schema fix completed successfully!")

if __name__ == "__main__":
    fix_database()
