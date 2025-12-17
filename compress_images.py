import os
from PIL import Image

def compress_images(directory, quality=85):
    """
    Compresses all JPG, JPEG, and PNG images in a directory.
    """
    for root, _, files in os.walk(directory):
        for file in files:
            if file.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
                filepath = os.path.join(root, file)
                try:
                    with Image.open(filepath) as img:
                        original_size = os.path.getsize(filepath)
                        
                        if img.mode == 'RGBA' and file.lower().endswith('.jpg'):
                             img = img.convert('RGB')

                        # Save with optimization
                        img.save(filepath, quality=quality, optimize=True)
                        
                        compressed_size = os.path.getsize(filepath)
                        reduction = (original_size - compressed_size) / original_size * 100
                        
                        if reduction > 0:
                            print(f"Compressed {filepath}")
                            print(f"  Original: {original_size / 1024:.2f} KB")
                            print(f"  Compressed: {compressed_size / 1024:.2f} KB")
                            print(f"  Reduction: {reduction:.2f}%")
                        else:
                            print(f"Skipped {filepath} (already optimized)")

                except Exception as e:
                    print(f"Error compressing {filepath}: {e}")

if __name__ == '__main__':
    static_dir = os.path.join(os.path.dirname(__file__), 'static')
    print(f"Scanning for images in: {static_dir}")
    compress_images(static_dir)
    print("\nImage compression complete.") 