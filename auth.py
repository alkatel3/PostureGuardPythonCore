import jwt
from functools import wraps
from flask import request, jsonify

JWT_SECRET = "sfhsdafhasdfhajsdgbasjdkhDJKFH;sdfsadfsdfasdfasdgasdbasdbasdbsdgdsgWGg"
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "http://localhost:7275"
JWT_AUDIENCE = "http://localhost:4200"


def token_required(f):
    """Декоратор для перевірки JWT токена з .NET бекенду"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        
        # Отримуємо токен з заголовка Authorization
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            try:
                # Формат: "Bearer <token>"
                parts = auth_header.split()
                if len(parts) == 2 and parts[0].lower() == 'bearer':
                    token = parts[1]
                else:
                    return jsonify({
                        'success': False,
                        'error': 'Invalid Authorization header format. Use: Bearer <token>'
                    }), 401
            except Exception as e:
                return jsonify({
                    'success': False,
                    'error': 'Invalid Authorization header'
                }), 401
        
        if not token:
            return jsonify({
                'success': False,
                'error': 'Authorization token is missing'
            }), 401
        
        try:
            # Декодуємо і валідуємо токен з такими ж параметрами як у .NET
            decoded = jwt.decode(
                token,
                JWT_SECRET,
                algorithms=[JWT_ALGORITHM],
                issuer=JWT_ISSUER,
                audience=JWT_AUDIENCE,
                options={
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True
                }
            )
            
            # Додаємо дані користувача до request
            # .NET зазвичай використовує ці claims:
            request.current_user = {
                'user_id': decoded.get('nameid') or decoded.get('sub'),  # User ID
                'email': decoded.get('email'),
                'username': decoded.get('unique_name') or decoded.get('name'),
                'roles': decoded.get('role', []),  # Ролі користувача
                'full_payload': decoded  # Повний payload для додаткових даних
            }
            
        except jwt.ExpiredSignatureError:
            return jsonify({
                'success': False,
                'error': 'Token has expired. Please login again.'
            }), 401
        except jwt.InvalidIssuerError:
            return jsonify({
                'success': False,
                'error': 'Invalid token issuer'
            }), 401
        except jwt.InvalidAudienceError:
            return jsonify({
                'success': False,
                'error': 'Invalid token audience'
            }), 401
        except jwt.InvalidTokenError as e:
            return jsonify({
                'success': False,
                'error': 'Invalid or malformed token'
            }), 401
        except Exception as e:
            return jsonify({
                'success': False,
                'error': 'Token validation failed'
            }), 500
        
        return f(*args, **kwargs)
    
    return decorated


def optional_token(f):
    """Декоратор для опціональної аутентифікації (не обов'язково)"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        
        if 'Authorization' in request.headers:
            auth_header = request.headers['Authorization']
            try:
                parts = auth_header.split()
                if len(parts) == 2 and parts[0].lower() == 'bearer':
                    token = parts[1]
            except:
                pass
        
        if token:
            try:
                decoded = jwt.decode(
                    token,
                    JWT_SECRET,
                    algorithms=[JWT_ALGORITHM],
                    issuer=JWT_ISSUER,
                    audience=JWT_AUDIENCE
                )
                
                request.current_user = {
                    'user_id': decoded.get('nameid') or decoded.get('sub'),
                    'email': decoded.get('email'),
                    'username': decoded.get('unique_name') or decoded.get('name'),
                    'roles': decoded.get('role', []),
                    'full_payload': decoded
                }
            except:
                request.current_user = None
        else:
            request.current_user = None
        
        return f(*args, **kwargs)
    
    return decorated


def require_role(required_role):
    """Декоратор для перевірки ролі користувача"""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not hasattr(request, 'current_user') or not request.current_user:
                return jsonify({
                    'success': False,
                    'error': 'Authentication required'
                }), 401
            
            user_roles = request.current_user.get('roles', [])
            
            # Якщо roles це рядок, перетворюємо в список
            if isinstance(user_roles, str):
                user_roles = [user_roles]
            
            if required_role not in user_roles:
                return jsonify({
                    'success': False,
                    'error': f'Insufficient permissions. Required role: {required_role}'
                }), 403
            
            return f(*args, **kwargs)
        return decorated
    return decorator