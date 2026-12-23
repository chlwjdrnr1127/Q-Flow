from models import data
from controllers import conn
from app_instance import app



if __name__ == "__main__": #모든 코드 분석은 main
    data.init_db()
    app.run(debug=False, port=5001)