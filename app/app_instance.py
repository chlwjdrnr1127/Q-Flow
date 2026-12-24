from flask import Flask

# Flask 앱 객체를 생성하고 HTML 템플릿 폴더를 지정한다.
app = Flask(__name__, template_folder="template")
