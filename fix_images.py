from app import db, Product
import os

STATIC_FOLDER = os.path.join(os.path.dirname(__file__), 'static')

def image_exists(image_path):
    if not image_path:
        return False
    return os.path.isfile(os.path.join(STATIC_FOLDER, image_path))

def fix_product_images():
    products = Product.query.all()
    changed = False
    for product in products:
        for i in range(1, 7):
            field = f'image_url{i}'
            image_path = getattr(product, field)
            if image_path and not image_exists(image_path):
                print(f"Product {product.id} ({product.name}): {field} missing file '{image_path}'")
                setattr(product, field, None)
                changed = True
    if changed:
        db.session.commit()
        print("Missing image fields set to None. Placeholders will now show for all missing images.")
    else:
        print("All product images are valid.")

if __name__ == '__main__':
    fix_product_images()
# This script scans all products and sets missing/empty image fields to None for robust placeholder fallback.
# Run this script manually if you want to repair image fields in the database.

import os
from app import app, db, Product

def fix_product_images():
    with app.app_context():
        products = Product.query.all()
        changed = False
        for product in products:
            for i in range(1, 7):
                field = f'image_url{i}'
                val = getattr(product, field, None)
                if not val or (isinstance(val, str) and val.strip() == ''):
                    if val is not None:
                        setattr(product, field, None)
                        changed = True
        if changed:
            db.session.commit()
            print("[fix_images] Fixed missing/empty product image fields.")
        else:
            print("[fix_images] No missing product image fields found.")

if __name__ == "__main__":
    fix_product_images()
