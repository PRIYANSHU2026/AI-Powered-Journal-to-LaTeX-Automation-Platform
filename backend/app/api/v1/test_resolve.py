import os
file_path = os.path.abspath(__file__)
backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(file_path))))
print("File:", file_path)
print("Backend dir:", backend_dir)
