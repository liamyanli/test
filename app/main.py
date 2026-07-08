from fastapi import FastAPI, Query, HTTPException
import httpx
import boto3
import json
import os
from datetime import datetime
from dotenv import load_dotenv
from typing import Optional
from botocore.exceptions import ClientError, NoCredentialsError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import random

app = FastAPI(
    title="Unsplash S3 API",
    description="获取 Unsplash 随机图片元数据并存储到 S3",
    version="1.0.0",
)

# 加载环境变量
load_dotenv()

# 环境变量配置
UNSPLASH_CLIENT_ID = os.getenv('UNSPLASH_CLIENT_ID')
AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID')
AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY')
AWS_REGION = os.getenv('AWS_REGION', 'us-east-1')  # 默认区域
S3_BUCKET_NAME = os.getenv('S3_BUCKET_NAME')

# 验证必要的环境变量
required_vars = {
    'UNSPLASH_CLIENT_ID': UNSPLASH_CLIENT_ID,
    'AWS_ACCESS_KEY_ID': AWS_ACCESS_KEY_ID,
    'AWS_SECRET_ACCESS_KEY': AWS_SECRET_ACCESS_KEY,
    'S3_BUCKET_NAME': S3_BUCKET_NAME
}

for var_name, var_value in required_vars.items():
    if not var_value:
        raise ValueError(f"{var_name} 环境变量未设置")

# 初始化 S3 客户端
s3_client = boto3.client(
    's3',
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    region_name=AWS_REGION
)

# 初始化调度器
scheduler = AsyncIOScheduler()

# 添加方向状态变量
current_orientation = "landscape"

def upload_json_to_s3(data: dict, filename: str) -> str:
    """
    将 JSON 数据上传到 S3
    
    Args:
        data: 要上传的字典数据
        filename: S3 中的文件名
    
    Returns:
        S3 对象的 URL
    """
    try:
        # 将字典转换为 JSON 字符串
        json_data = json.dumps(data, indent=2, ensure_ascii=False)
        
        # 上传到 S3
        s3_client.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=filename,
            Body=json_data.encode('utf-8'),
            ContentType='application/json',
            Metadata={
                'upload_time': datetime.now().isoformat(),
                'source': 'unsplash_api'
            }
        )
        
        # 返回 S3 对象 URL
        s3_url = f"https://{S3_BUCKET_NAME}.s3.{AWS_REGION}.amazonaws.com/{filename}"
        return s3_url
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"S3 上传失败: {e.response['Error']['Message']}"
        )
    except NoCredentialsError:
        raise HTTPException(
            status_code=500,
            detail="AWS 凭证配置错误"
        )

def generate_filename(query: str = None, count: int = 1, orientation: str = None) -> str:
    """
    生成文件名
    
    Args:
        query: 搜索关键词
        count: 图片数量
        orientation: 图片方向
    
    Returns:
        生成的文件名
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    query_part = f"_{query}" if query else ""
    orientation_part = f"_{orientation}" if orientation else ""
    return f"unsplash_images/{timestamp}_count{count}{orientation_part}{query_part}.json"

async def fetch_and_store_images():
    """
    定时任务：获取 Unsplash 图片并存储到 S3
    """
    global current_orientation
    
    try:
        # 构建请求URL和参数
        url = "https://api.unsplash.com/photos/random"
        params = {
            "client_id": UNSPLASH_CLIENT_ID,
            "count": 5,  # 每次获取5张图片
            "orientation": current_orientation
        }
        
        # 使用异步HTTP请求获取数据
        async with httpx.AsyncClient() as client:
            response = await client.get(url, params=params)
            
        if response.status_code != 200:
            print(f"定时任务获取图片失败: {response.text}")
            return
            
        # 获取响应数据
        image_data = response.json()
        
        # 准备存储的数据
        result = {
            "success": True,
            "data": image_data,
            "metadata": {
                "count": 5,
                "orientation": current_orientation,
                "timestamp": datetime.now().isoformat(),
                "source": "scheduled_task"
            }
        }
        
        # 生成文件名并上传到 S3
        filename = generate_filename(count=5, orientation=current_orientation)
        s3_url = upload_json_to_s3(result, filename)
        print(f"定时任务成功上传图片到 S3: {s3_url}")
        
        # 切换方向
        current_orientation = "portrait" if current_orientation == "landscape" else "landscape"
        print(f"下次定时任务将使用方向: {current_orientation}")
        
    except Exception as e:
        print(f"定时任务执行出错: {str(e)}")

@app.get("/images/random")
async def get_random_images_from_s3(
    orientation: Optional[str] = Query(
        default=None,
        regex="^(landscape|portrait)$",
        description="图片方向：landscape 或 portrait"
    )
):
    """从 S3 中随机获取一个图片元数据文件"""
    try:
        # 列出 S3 中的所有文件
        response = s3_client.list_objects_v2(
            Bucket=S3_BUCKET_NAME,
            Prefix="unsplash_images/"
        )
        
        if 'Contents' not in response:
            raise HTTPException(
                status_code=404,
                detail="S3 中没有找到图片元数据文件"
            )
            
        # 获取所有文件
        files = response['Contents']
        
        # 如果指定了方向，过滤文件
        if orientation:
            filtered_files = [
                file for file in files 
                if f"_{orientation}.json" in file['Key']
            ]
            if not filtered_files:
                raise HTTPException(
                    status_code=404,
                    detail=f"没有找到方向为 {orientation} 的图片文件"
                )
            files = filtered_files
        
        # 随机选择一个文件
        random_file = random.choice(files)
        print(f"从 S3 获取的文件名: {random_file['Key']}")
        # 获取文件内容
        file_response = s3_client.get_object(
            Bucket=S3_BUCKET_NAME,
            Key=random_file['Key']
        )
        
        # 读取并解析 JSON 内容
        content = file_response['Body'].read().decode('utf-8')
        return json.loads(content)
        
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchKey':
            raise HTTPException(status_code=404, detail="文件未找到")
        else:
            raise HTTPException(
                status_code=500,
                detail=f"S3 操作失败: {e.response['Error']['Message']}"
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"服务器内部错误: {str(e)}")

@app.get("/s3/list")
async def list_s3_files(prefix: str = Query(default="unsplash_images/", description="文件前缀")):
    """列出 S3 中的文件"""
    try:
        response = s3_client.list_objects_v2(
            Bucket=S3_BUCKET_NAME,
            Prefix=prefix
        )
        
        files = []
        if 'Contents' in response:
            for obj in response['Contents']:
                files.append({
                    "filename": obj['Key'],
                    "size": obj['Size'],
                    "last_modified": obj['LastModified'].isoformat(),
                    "url": f"https://{S3_BUCKET_NAME}.s3.{AWS_REGION}.amazonaws.com/{obj['Key']}"
                })
        
        return {
            "success": True,
            "bucket": S3_BUCKET_NAME,
            "prefix": prefix,
            "files": files,
            "count": len(files)
        }
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"S3 列表获取失败: {e.response['Error']['Message']}"
        )

@app.get("/s3/download/{filename:path}")
async def download_from_s3(filename: str):
    """从 S3 下载文件内容"""
    try:
        response = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=filename)
        content = response['Body'].read().decode('utf-8')
        
        return {
            "success": True,
            "filename": filename,
            "content": json.loads(content)
        }
        
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchKey':
            raise HTTPException(status_code=404, detail="文件未找到")
        else:
            raise HTTPException(
                status_code=500,
                detail=f"S3 下载失败: {e.response['Error']['Message']}"
            )

@app.delete("/s3/delete/{filename:path}")
async def delete_file_from_s3(filename: str):
    """根据文件名从 S3 删除文件"""
    try:
        s3_client.delete_object(Bucket=S3_BUCKET_NAME, Key=filename)
        return {"success": True, "message": f"文件 {filename} 已成功删除"}
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchKey':
            raise HTTPException(status_code=404, detail="文件未找到")
        else:
            raise HTTPException(
                status_code=500,
                detail=f"S3 删除失败: {e.response['Error']['Message']}"
            )

@app.get("/test/fetch")
async def test_fetch_images():
    """立即执行一次图片获取任务（用于测试）"""
    try:
        await fetch_and_store_images()
        return {"success": True, "message": "测试任务执行完成，请查看控制台输出"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"测试任务执行失败: {str(e)}")

@app.on_event("startup")
async def startup_event():
    """应用启动时验证 S3 连接并启动定时任务"""
    try:
        # 验证 S3 连接
        s3_client.head_bucket(Bucket=S3_BUCKET_NAME)
        print(f"✅ S3 连接成功，bucket: {S3_BUCKET_NAME}")
        
        # 启动定时任务
        scheduler.add_job(
            fetch_and_store_images,
            trigger=CronTrigger(hour='*'),  # 每小时执行一次
            id='fetch_unsplash_images',
            replace_existing=True
        )
        scheduler.start()
        print("✅ 定时任务已启动")
        
    except ClientError as e:
        print(f"❌ S3 连接失败: {e}")
        raise

@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时停止定时任务"""
    scheduler.shutdown()
    print("定时任务已停止")

# 启动命令：uvicorn main:app --reload
# 启动命令：uvicorn main:app --reload