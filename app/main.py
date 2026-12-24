# Q-Flow 실행 시작점: DB 초기화와 Flask 서버 실행
from models import data
from controllers import conn # 라우팅 함수들을 불러온다.
from app_instance import app # 생성된 Flask 앱 객체를 가져온다.



if __name__ == "__main__": #모든 코드 분석은 main
    data.init_db() # 검사 기록 DB 테이블 준비
    app.run(debug=False, port=5001) # 5001번 포트에서 서버 실행