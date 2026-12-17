from flask import Flask
from app.models import data



app = Flask(__name__)

if __name__ == "__main__":
    data.init_db()
    app.run(debug=False, port=5001)