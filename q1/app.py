import jwt
import time
import os
import boto3
from flask import Flask, request, jsonify, redirect
from functools import wraps
from boto3.dynamodb.conditions import Key

app = Flask(__name__)
app.json.sort_keys = False
AWS_REGION = os.environ.get("AWS_REGION", "us-west-2")
DYNAMODB_TABLE = os.environ.get("DYNAMODB_TABLE", "arxiv-papers")
dynamodb = boto3.resource('dynamodb', region_name=AWS_REGION)
paper_table = dynamodb.Table(DYNAMODB_TABLE)

SECRET_KEY = "your-secret-key"  # Hardcoded is fine for this assignment

def create_token(username):
    payload = {
        "sub": username,
        "iat": int(time.time()),
        "exp": int(time.time()) + 3600,
        "role": "admin"
    }
    return jwt.encode(payload, SECRET_KEY, algorithm="HS256")

USERS = {
    "admin": "secret",
    "viewer": "readonly"
}

# Part A Unprotected

START_TIME = time.time()
request_data = {"total": 0, "by_status": {}}

@app.after_request
def update_stats(response):
    response_status = str(response.status_code)
    request_data["total"] += 1
    request_data["by_status"][response_status] = request_data["by_status"].get(response_status, 0) + 1
    return response

@app.route('/api/stats', methods=['GET'])
def track_sever_stats():
    uptime = int(time.time() - START_TIME)
    return jsonify({
        "status": "healthy",
        "uptime_seconds": uptime,
        "region": AWS_REGION,
        "table": DYNAMODB_TABLE,
        "requests": request_data
    }), 200
    
@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    username = data.get('username')
    password = data.get('password')

    if username in USERS:
        if USERS[username] == password:
            user_token = create_token(username)
            return jsonify({"token": user_token, "expires_in": 3600}), 200
    
    return jsonify({"error": "Invalid credentials"}), 401

# Part B

def require_auth(function):
    @wraps(function)
    def decorated(*args, **kwargs):
        auth_token = request.headers.get('Authorization')
        if not auth_token:
            return jsonify({"error": "Missing or invalid token"}), 401
        if not auth_token.startswith('Bearer '):
            return jsonify({"error": "Missing or invalid token"}), 401
        
        try:
            token_parts = auth_token.split(" ")[1]
            token_bytes = token_parts.encode('utf-8')
            payload = jwt.decode(token_bytes, SECRET_KEY, algorithms=["HS256"])
            request.user = payload
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Missing or invalid token"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "Missing or invalid token"}), 401
            
        return function(*args, **kwargs)
    return decorated

# Part A Protected

@app.route('/api/papers', methods=['GET'])
@require_auth
def get_papers_category():
    category = request.args.get('category')
    if not category:
        return jsonify({"error": "Missing or invalid parameters"}), 400
    
    limit = int(request.args.get('limit', 20))
    
    response = paper_table.query(KeyConditionExpression=Key('PK').eq(f"CATEGORY#{category}"), Limit=limit, ScanIndexForward=False)
    query_output = response.get('Items', [])
    return jsonify({"category": category,
        "papers": query_output,
        "count": len(query_output)
    }), 200

@app.route('/api/papers/<arxiv_id>', methods=['GET'])
@require_auth
def get_paper_id(arxiv_id):
    response = paper_table.query(
        IndexName='PaperIdIndex',
        KeyConditionExpression=Key('GSI2PK').eq(f"ARXIV#{arxiv_id}")
    )
    query_output = response.get('Items', [])
    if not query_output:
        return jsonify({"error": "Paper not found", "arxiv_id": arxiv_id}), 404
    detail_output = query_output[0]
    return jsonify({"arxiv_id": detail_output.get("arxiv_id"),
        "title": detail_output.get("title"),
        "authors": detail_output.get("authors"),
        "abstract": detail_output.get("abstract"),
        "categories": detail_output.get("categories"),
        "published": detail_output.get("published")}), 200

@app.route('/api/papers/author/<author_name>', methods=['GET'])
@require_auth
def get_papers_author(author_name):
    response = paper_table.query(
        IndexName='AuthorIndex',
        KeyConditionExpression=Key('GSI1PK').eq(f"AUTHOR#{author_name}")
    )
    query_output = response.get('Items', [])
    return jsonify({"author": author_name, "papers": query_output, "count": len(query_output)}), 200

@app.route('/api/papers/search', methods=['GET'])
@require_auth
def get_papers_date_range():
    category = request.args.get('category')
    if not category:
        return jsonify({"error": "Missing or invalid parameters"}), 400
    
    start = request.args.get('start')
    if not start:
        return jsonify({"error": "Missing or invalid parameters"}), 400
    
    end = request.args.get('end')
    if not end:
        return jsonify({"error": "Missing or invalid parameters"}), 400
    
    response = paper_table.query(KeyConditionExpression=Key('PK').eq(f"CATEGORY#{category}") & Key('SK').between(start, end))
    query_output = response.get('Items', [])
    return jsonify({"category": category,
                    "start": start,
                    "end": end,
                    "papers": query_output,
                    "count": len(query_output)
    }), 200
    
@app.route('/api/papers/keyword/<keyword>', methods=['GET'])
@require_auth
def get_paper_keyword(keyword):
    limit = int(request.args.get('limit', 20))
    response = paper_table.query(
        IndexName='KeywordIndex',
        KeyConditionExpression=Key('GSI3PK').eq(f"KEYWORD#{keyword}"),
        Limit=limit,
        ScanIndexForward=False
    )
    query_output = response.get('Items', [])
    return jsonify({"keyword": keyword,
                    "papers": query_output,
                    "count": len(query_output)
    }), 200

@app.route('/api/papers/<arxiv_id>/arxiv', methods=['GET'])
@require_auth
def get_arxiv_org(arxiv_id):
    response = paper_table.query(
        IndexName='PaperIdIndex',
        KeyConditionExpression=Key('GSI2PK').eq(f"ARXIV#{arxiv_id}")
    )
    query_output = response.get('Items', [])
    if not query_output:
        return jsonify({"error": "Resource not found"}), 404
    
    return redirect(f"https://arxiv.org/abs/{arxiv_id}", code=302)
    
if __name__ == '__main__':
    app.run(host="0.0.0.0", port=8080, debug=True, threaded=False)