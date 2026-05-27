# ====== 先导入所有必要依赖（放在文件最顶部） ======
import logging
import csv
import uuid
from io import StringIO
import datetime
from flask import Flask, render_template, request, redirect, url_for, jsonify, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
import trueskill

# ====== 初始化配置（必须在路由前） ======
app = Flask(__name__)
# 设置总评价页数（根据你的项目修改，比如50页）
TOTAL_PAGES = 20
# 务必替换为你自己的随机秘钥（可随便写一串字符）
app.secret_key = "your-secret-key-1234567890"
# 数据库路径（生成在项目根目录，方便查找）
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///streetview.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
csrf = CSRFProtect(app)  # 启用CSRF保护

# --------------------------
# 阿里云OSS配置（已按你的Bucket填好，无需修改）
# --------------------------
# 格式：https://你的Bucket名称.oss-cn-你的地域.aliyuncs.com/
OSS_BASE_URL = "https://streetview-images.oss-cn-hangzhou.aliyuncs.com/"

# ====== 全局常量（根据你的业务调整） ======
# 评价维度
DIMENSIONS = [
    'natural', 'beautiful', 'safe', 'disordered',
    'lively', 'prosperous', 'relaxed', 'depressed', 'overall'
]

# 维度的中文显示名称（和你的表单问题一一对应）
DIMENSION_NAMES = {
    'natural': '更自然',
    'beautiful': '更美丽',
    'safe': '更安全',
    'disordered': '更无序',
    'lively': '更生动',
    'prosperous': '更繁荣',
    'relaxed': '更放松',
    'depressed': '更压抑',
    'overall': '整体街道感知更好'
}

# 评分选项
RATING_OPTIONS = [1, 2, 3, 4, 5]
# 总评价页数
TARGET_RATINGS = 5

# ====== 数据库模型（如果还没定义，补充在这里） ======
class Session(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    start_time = db.Column(db.DateTime, default=datetime.datetime.now)
    end_time = db.Column(db.DateTime)
    total_time = db.Column(db.Integer)  # 总时长（秒）
    gender = db.Column(db.String(10))
    age = db.Column(db.String(20))  # 年龄段
    residence = db.Column(db.String(50))  # 常住地
    education = db.Column(db.String(50))  # 学历
    occupation = db.Column(db.String(50))  # 职业
    transport = db.Column(db.String(200))  # 出行方式（逗号分隔）
    familiar_cd = db.Column(db.String(10))  # 成都熟悉度
    familiar_cq = db.Column(db.String(10))  # 重庆熟悉度
    major = db.Column(db.String(50))  # 专业背景
    attention_check = db.Column(db.Boolean)  # 注意力检测
    consistency_check = db.Column(db.Boolean)  # 一致性检测
    is_valid = db.Column(db.Boolean)  # 样本是否有效

class Image(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), unique=True)
    city = db.Column(db.String(20))
    # 各维度TrueSkill参数
    safety_mu = db.Column(db.Float, default=25.0)
    safety_sigma = db.Column(db.Float, default=8.333)
    safety_count = db.Column(db.Integer, default=0)
    comfort_mu = db.Column(db.Float, default=25.0)
    comfort_sigma = db.Column(db.Float, default=8.333)
    comfort_count = db.Column(db.Integer, default=0)
    attractiveness_mu = db.Column(db.Float, default=25.0)
    attractiveness_sigma = db.Column(db.Float, default=8.333)
    attractiveness_count = db.Column(db.Integer, default=0)
    liveliness_mu = db.Column(db.Float, default=25.0)
    liveliness_sigma = db.Column(db.Float, default=8.333)
    liveliness_count = db.Column(db.Integer, default=0)

class PageResponse(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.String(36), db.ForeignKey('session.id'))
    page_num = db.Column(db.Integer)
    image_a_id = db.Column(db.Integer)
    image_b_id = db.Column(db.Integer)
    start_time = db.Column(db.DateTime, default=datetime.datetime.now)
    end_time = db.Column(db.DateTime)
    
    # 各维度评分（必须是String(10)，因为值是A/B/draw）
    natural_rating = db.Column(db.String(10))
    beautiful_rating = db.Column(db.String(10))
    safe_rating = db.Column(db.String(10))
    disordered_rating = db.Column(db.String(10))
    lively_rating = db.Column(db.String(10))
    prosperous_rating = db.Column(db.String(10))
    relaxed_rating = db.Column(db.String(10))
    depressed_rating = db.Column(db.String(10))
    overall_rating = db.Column(db.String(10))
    
    # 检测相关
    is_repeat = db.Column(db.Boolean, default=False)
    is_attention = db.Column(db.Boolean, default=False)

# ====== 工具函数（按需补充实现） ======
def generate_session_id():
    """生成唯一会话ID"""
    return str(uuid.uuid4())

def get_pair(session_id, page_num):
    """根据page_num生成不同的图片对"""
    all_images = Image.query.all()
    if len(all_images) < 2:
        return None, None
    
    # 用page_num做种子，确保每次生成的图片对不同
    import random
    random.seed(page_num)
    selected = random.sample(all_images, 2)
    return selected[0].id, selected[1].id

def update_trueskill(winner_id, loser_id, dimension, is_draw=False):
    """更新TrueSkill评分（需根据你的逻辑实现）"""
    pass

def import_images():
    """带详细日志的图片导入函数（仅本地开发时使用）"""
    import os
    # --------------------------
    # 关键修改1：部署模式下直接跳过，不执行本地文件操作
    # --------------------------
    if not app.debug:
        print("[导入日志] 部署模式下，跳过本地图片导入，直接从数据库读取文件名")
        return 0

    # --------------------------
    # 以下代码仅在本地开发（app.debug=True）时执行
    # --------------------------
    # 用绝对路径，确保能找到本地的图片文件夹
    images_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'images')
    print(f"[导入日志] 本地图片文件夹路径: {images_dir}")

    # 1. 先检查文件夹是否存在
    if not os.path.exists(images_dir):
        print(f"[导入日志] ✖ 错误: 本地图片文件夹不存在! 请检查路径")
        return 0

    # 2. 列出文件夹里的所有文件，筛选有效图片
    all_files = os.listdir(images_dir)
    print(f"[导入日志] 本地文件夹共有{len(all_files)}个文件")
    valid_extensions = ('.jpg', '.jpeg', '.png')  # 只处理这三种格式
    count = 0

    # 3. 遍历文件，导入有效图片（保留你原来的city="成都"参数）
    for filename in all_files:
        file_path = os.path.join(images_dir, filename)
        if not os.path.isfile(file_path):
            continue  # 跳过文件夹

        if filename.lower().endswith(valid_extensions):
            print(f"[导入日志] 正在处理图片: {filename}")
            # 检查图片是否已导入（避免重复）
            if not Image.query.filter_by(filename=filename).first():
                # 保留你原来的city="成都"参数，不影响数据库结构
                new_image = Image(filename=filename, city="成都")
                db.session.add(new_image)
                count += 1
                print(f"[导入日志] ✅ 新增图片: {filename}")

    # 4. 提交所有导入操作
    db.session.commit()
    print(f"[导入日志] 🎉 导入完成! 总共新增{count}张图片")
    return count

# 路由部分保持不变
@app.route('/import-images')
def import_images_route():
    count = import_images()
    return f"图片导入完成！新增{count}张"

@app.route('/check-images')
def check_images():
    # 直接统计Image表里的记录数
    image_count = Image.query.count()
    return f"✅ 数据库里共有 {image_count} 张图片"

def get_field_name(field):
    """字段名转中文提示"""
    name_map = {
        'age': '年龄',
        'gender': '性别',
        'residence': '常住地',
        'education': '最高学历',
        'occupation': '职业'
    }
    return name_map.get(field, field)

# ====== 核心路由（修正后完整版本） ======
@app.route('/')
def index():
    """首页：知情同意书"""
    return render_template('consent.html')

@app.route('/start', methods=['POST'])
def start():
    """开始答题：生成会话ID，跳转到人口统计页"""
    session_id = generate_session_id()
    # 创建新会话记录
    new_session = Session(id=session_id)
    db.session.add(new_session)
    db.session.commit()
    return redirect(url_for('show_demographics', session_id=session_id))

@app.route('/demographics/<session_id>')
def show_demographics(session_id):
    """显示人口统计表单（带session_id参数）"""
    return render_template('demographics.html', session_id=session_id)

@app.route('/submit-demographics', methods=['POST'])
def submit_demographics():
    """处理人口统计表单提交（核心修正版）"""
    try:
        session_id = request.form.get('session_id')
        if not session_id:
            return render_template('demographics.html', 
                                   session_id='',
                                   error="会话ID缺失，请刷新页面重试")

        # 1. 获取并验证表单数据
        form_data = {
            "age": request.form.get('age'),
            "gender": request.form.get('gender'),
            "residence": request.form.get('residence'),
            "education": request.form.get('education'),
            "occupation": request.form.get('occupation'),
            "transportation": request.form.getlist('transportation')
        }

        # 验证出行方式（1-3种）
        transport_count = len(form_data['transportation'])
        if transport_count < 1 or transport_count > 3:
            return render_template('demographics.html', 
                                   session_id=session_id,
                                   error="出行方式请选择1-3种")
        
        # 验证必填项
        required_fields = ['age', 'gender', 'residence', 'education', 'occupation']
        for field in required_fields:
            if not form_data[field]:
                return render_template('demographics.html', 
                                       session_id=session_id,
                                       error=f"请填写{get_field_name(field)}")

        # 2. 更新数据库Session记录
        session = Session.query.get(session_id)
        session.age = form_data['age']
        session.gender = form_data['gender']
        session.residence = form_data['residence']
        session.education = form_data['education']
        session.occupation = form_data['occupation']
        session.transport = ','.join(form_data['transportation'])
        db.session.commit()

        # 3. 提交成功，跳转到指导语页
        return redirect(url_for('instructions', session_id=session_id))

    except Exception as e:
        db.session.rollback()
        logging.error(f"提交人口统计失败：{str(e)}")
        return render_template('demographics.html', 
                               session_id=request.form.get('session_id', ''),
                               error=f"提交失败：{str(e)}")

@app.route('/instructions/<session_id>')
def instructions(session_id):
    """实验指导语页（带session_id参数）"""
    return render_template('instructions.html', session_id=session_id)

@app.route('/evaluate/<session_id>/<int:page_num>')
def evaluate(session_id, page_num):
    """评价页：适配图片竖列排放+维度选项"""
    # 页面范围保护：防止访问超过总页数的页面
    if page_num < 1 or page_num > TOTAL_PAGES:
        return redirect(url_for('index'))

    # 获取配对图片ID
    img_a_id, img_b_id = get_pair(session_id, page_num)
    
    # 查询图片信息，增加None校验
    image1 = Image.query.get(img_a_id)
    image2 = Image.query.get(img_b_id)

    # 关键：如果图片不存在，直接返回错误（防止模板报错）
    if not image1 or not image2:
        return "图片数据加载失败，请重试", 404

    # 生成OSS图片URL（必须保留，模板里的img标签用）
    img1_url = OSS_BASE_URL + image1.filename
    img2_url = OSS_BASE_URL + image2.filename

    return render_template(
        'evaluate.html',
        session_id=session_id,
        page_num=page_num,
        image1=image1,  # 必须传！模板里的隐藏字段需要image1.id
        image2=image2,  # 必须传！模板里的隐藏字段需要image2.id
        img1_url=img1_url,  # 必须传！模板里的img标签用
        img2_url=img2_url,  # 必须传！模板里的img标签用
        dimensions=DIMENSIONS,
        dimension_names=DIMENSION_NAMES,
        rating_options=RATING_OPTIONS,
        total_pages=TOTAL_PAGES
    )

@app.route('/submit-evaluation', methods=['POST'])
def submit_evaluation():
    """提交单页评价结果，跳转到下一页"""
    try:
        print("表单提交的数据：", request.form.to_dict())
        # 1. 获取表单提交的所有参数
        session_id = request.form.get('session_id')
        page_num = int(request.form.get('page_num'))
        image_a_id = int(request.form.get('image_a_id'))
        image_b_id = int(request.form.get('image_b_id'))

        # 2. 创建评价记录对象
        response = PageResponse(
            session_id=session_id,
            page_num=page_num,
            image_a_id=image_a_id,
            image_b_id=image_b_id,
            start_time=datetime.datetime.now()
        )

        # 3. 保存各维度评分（已修正表单获取方式！）
        for dim in DIMENSIONS:
            rating_value = request.form.get(dim)  # 直接从表单获取dim的值
            print(f"[DEBUG] 维度 {dim} 的值：{rating_value}")
            setattr(response, f'{dim}_rating', rating_value)

        db.session.add(response)

        # 4. 更新TrueSkill评分（同步修正获取方式）
        for dim in DIMENSIONS:
            rating = request.form.get(dim)
            if rating == 'draw':
                update_trueskill(image_a_id, image_b_id, dim, is_draw=True)
            elif rating in ['A']:
                update_trueskill(image_a_id, image_b_id, dim)
            elif rating in ['B']:
                update_trueskill(image_b_id, image_a_id, dim)

        # 提交数据库
        db.session.commit()
        print(f"✅ 评价保存成功！session_id: {session_id}, page_num: {page_num}")
        print(f"   评分：natural={response.natural_rating}, beautiful={response.beautiful_rating}")

        # 5. 跳转逻辑
        if page_num >= TOTAL_PAGES:
            # 最后一页：跳转到感谢页
            session = Session.query.get(session_id)
            session.end_time = datetime.datetime.now()
            session.total_time = int((session.end_time - session.start_time).total_seconds())
            db.session.commit()
            return redirect(url_for('thankyou', session_id=session_id))
        else:
            # 非最后一页：跳转到下一页
            return redirect(url_for('evaluate', session_id=session_id, page_num=page_num + 1))

    except Exception as e:
        db.session.rollback()
        logging.error(f"提交评价失败：{str(e)}")
        return "提交失败，请重试", 500

@app.route('/thankyou/<session_id>')
def thankyou(session_id):
    session = Session.query.get(session_id)
    return render_template('thankyou.html', session=session)

@app.route('/export')
def export_data():
    """导出所有数据为CSV（优化格式）"""
    output = StringIO()
    writer = csv.writer(output)

    # 1. 图片评分数据
    writer.writerow(
        ['图片ID', '文件名', '城市'] +
        [f'{DIMENSION_NAMES[dim]}_mu' for dim in DIMENSIONS] +
        [f'{DIMENSION_NAMES[dim]}_sigma' for dim in DIMENSIONS] +
        [f'{DIMENSION_NAMES[dim]}_评价次数' for dim in DIMENSIONS]
    )
    for img in Image.query.all():
        row = [img.id, img.filename, img.city]
        for dim in DIMENSIONS:
            row.append(getattr(img, f'{dim}_mu'))
            row.append(getattr(img, f'{dim}_sigma'))
            row.append(getattr(img, f'{dim}_count'))
        writer.writerow(row)

    # 2. 被试会话数据
    writer.writerow([])
    writer.writerow([
        '会话ID', '开始时间', '结束时间', '总时长(秒)', '性别', '年龄段',
        '居住地', '成都熟悉度', '重庆熟悉度', '职业/身份', '出行方式',
        '专业背景', '注意力检测通过', '一致性检测通过', '样本是否有效'
    ])
    for session in Session.query.all():
        row = [
            session.id,
            session.start_time.strftime('%Y-%m-%d %H:%M:%S') if session.start_time else '',
            session.end_time.strftime('%Y-%m-%d %H:%M:%S') if session.end_time else '',
            session.total_time or '',
            session.gender or '',
            session.age or '',
            session.residence or '',
            session.familiar_cd or '',
            session.familiar_cq or '',
            session.occupation or '',
            session.transport or '',
            session.major or '',
            session.attention_check or '',
            session.consistency_check or '',
            session.is_valid or ''
        ]
        writer.writerow(row)

    # 3. 答题记录数据
    writer.writerow([])
    writer.writerow(
        ['答题ID', '会话ID', '页码', '图片AID', '图片BID'] +
        [f'{DIMENSION_NAMES[dim]}_评分' for dim in DIMENSIONS] +
        ['是否重复题', '是否注意力题', '开始时间', '结束时间']
    )
    for resp in PageResponse.query.all():
        row = [
            resp.id, resp.session_id, resp.page_num, resp.image_a_id, resp.image_b_id
        ]
        for dim in DIMENSIONS:
            row.append(getattr(resp, f'{dim}_rating') or '')
        row.extend([
            resp.is_repeat, resp.is_attention,
            resp.start_time.strftime('%Y-%m-%d %H:%M:%S') if resp.start_time else '',
            resp.end_time.strftime('%Y-%m-%d %H:%M:%S') if resp.end_time else ''
        ])
        writer.writerow(row)

    output.seek(0)
    filename = f'街景评价数据_{datetime.datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
    return send_file(
        output,
        mimetype='text/csv',
        as_attachment=True,
        download_name=filename
    )


if __name__ == '__main__':
    # --------------------------
    # 关键修改：在进入with块前，强制设置app.debug=True
    # 确保with块里的导入逻辑能正常执行
    # --------------------------
    app.debug = True  # 必须放在with块外面！
    with app.app_context():
        # 1. 创建数据库表
        db.create_all()
        print("[初始化] ✅ 数据库表创建完成")
        
        # 2. 调用导入函数（此时app.debug=True，会执行本地导入）
        count = import_images()
        print(f"[强制导入结果] 新增{count}张图片")
        
        # 3. 检查数据库里的图片数量
        final_count = Image.query.count()
        print(f"[最终检查] 数据库里共有{final_count}张图片")

    # 启动服务（本地开发时debug=True，部署时Render会用Procfile覆盖）
    app.run(debug=True, host='0.0.0.0', port=8081)