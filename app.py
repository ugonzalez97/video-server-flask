from flask import Flask, render_template, request, send_from_directory, url_for, session, redirect
import os
from pathlib import Path
from datetime import datetime
import subprocess
import mimetypes
import secrets

app = Flask(__name__)

# Configuración de la sesión (genera una clave secreta aleatoria)
app.secret_key = secrets.token_hex(32)

 # CAUTION! SAMPLE PROJECT! NOT SAFE!
ACCESS_CODE = '1234' # CAUTION! SAMPLE PROJECT! NOT SAFE!
 # CAUTION! SAMPLE PROJECT! NOT SAFE!

# Asegurar que los tipos MIME están configurados correctamente
mimetypes.init()
mimetypes.add_type('video/mp4', '.mp4')
mimetypes.add_type('video/webm', '.webm')
mimetypes.add_type('video/ogg', '.ogv')
mimetypes.add_type('video/x-matroska', '.mkv')

@app.template_filter('timestamp_to_date')
def timestamp_to_date(timestamp):
    """Convierte timestamp a fecha legible"""
    return datetime.fromtimestamp(timestamp).strftime('%d/%m/%Y %H:%M')

# Carpeta donde se almacenan los videos
VIDEOS_FOLDER = '/home/ubuntu/Videos/export_samba'
THUMBNAILS_FOLDER = 'static/thumbnails'

def login_required(f):
    """Decorador para requerir autenticación"""
    def decorated_function(*args, **kwargs):
        if not session.get('authenticated'):
            return redirect('/login')
        return f(*args, **kwargs)
    decorated_function.__name__ = f.__name__
    return decorated_function

def generate_thumbnail(video_path, thumbnail_path):
    """Genera una miniatura del video usando ffmpeg"""
    try:
        # Crear directorio de miniaturas si no existe
        Path(THUMBNAILS_FOLDER).mkdir(parents=True, exist_ok=True)
        
        # Generar miniatura en el segundo 1 del video
        cmd = [
            'ffmpeg', '-i', video_path,
            '-ss', '00:00:01',
            '-vframes', '1',
            '-vf', 'scale=320:-1',
            '-y',  # Sobrescribir si existe
            thumbnail_path
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        return True
    except Exception:
        return False

def get_video_files():
    """Obtiene la lista de archivos de video con su información"""
    video_extensions = {'.mp4', '.avi', '.mov', '.mkv', '.webm', '.flv'}
    videos = []
    
    videos_path = Path(VIDEOS_FOLDER)
    if videos_path.exists():
        for file in videos_path.iterdir():
            if file.is_file() and file.suffix.lower() in video_extensions:
                stats = file.stat()
                
                # Generar miniatura si no existe
                thumbnail_name = f"{file.stem}.jpg"
                thumbnail_path = Path(THUMBNAILS_FOLDER) / thumbnail_name
                
                if not thumbnail_path.exists():
                    generate_thumbnail(str(file), str(thumbnail_path))
                
                has_thumbnail = thumbnail_path.exists()
                
                videos.append({
                    'nombre': file.name,
                    'ruta': file.name,  # Solo el nombre para la URL
                    'tamano': stats.st_size,
                    'fecha': stats.st_mtime,
                    'miniatura': thumbnail_name if has_thumbnail else None
                })
    
    return videos

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Página de inicio de sesión"""
    if session.get('authenticated'):
        return redirect('/')
    
    error = None
    if request.method == 'POST':
        code = request.form.get('code', '')
        if code == ACCESS_CODE:
            session['authenticated'] = True
            return redirect('/')
        else:
            error = 'Código incorrecto'
    
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    """Cerrar sesión"""
    session.pop('authenticated', None)
    return redirect('/login')

@app.route('/')
@login_required
def index():
    # Obtener parámetros de ordenamiento y paginación
    orden = request.args.get('orden', 'fecha')  # Por defecto: más recientes
    pagina = request.args.get('pagina', 1, type=int)
    por_pagina = 20
    
    videos = get_video_files()
    
    # Ordenar videos según el parámetro
    if orden == 'nombre':
        videos.sort(key=lambda x: x['nombre'].lower())
    elif orden == 'tamano':
        videos.sort(key=lambda x: x['tamano'], reverse=True)
    elif orden == 'fecha':
        videos.sort(key=lambda x: x['fecha'], reverse=True)
    
    # Calcular paginación
    total_videos = len(videos)
    total_paginas = (total_videos + por_pagina - 1) // por_pagina
    
    # Asegurar que la página esté en el rango válido
    pagina = max(1, min(pagina, total_paginas if total_paginas > 0 else 1))
    
    # Obtener videos de la página actual
    inicio = (pagina - 1) * por_pagina
    fin = inicio + por_pagina
    videos_pagina = videos[inicio:fin]
    
    return render_template('index.html', 
                         videos=videos_pagina, 
                         orden_actual=orden,
                         pagina_actual=pagina,
                         total_paginas=total_paginas,
                         total_videos=total_videos)

@app.route('/videos/<path:filename>')
@login_required
def serve_video(filename):
    """Sirve archivos de video con soporte completo de Range Requests para iOS/Safari"""
    try:
        from flask import Response
        from werkzeug.utils import safe_join
        import re
        
        # Ruta segura al archivo
        file_path = safe_join(VIDEOS_FOLDER, filename)
        
        if not os.path.exists(file_path):
            print(f"Video no encontrado: {file_path}")
            return "Video no encontrado", 404
        
        # Obtener el tamaño del archivo
        file_size = os.path.getsize(file_path)
        
        # Obtener el tipo MIME
        mimetype = mimetypes.guess_type(filename)[0]
        if not mimetype:
            mimetype = 'video/mp4'
        
        # Parsear el header Range
        range_header = request.headers.get('Range', None)
        
        if not range_header:
            # Sin range request, enviar archivo completo
            print(f"Sirviendo video completo: {filename}")
            with open(file_path, 'rb') as f:
                data = f.read()
            
            response = Response(data, 200, mimetype=mimetype, direct_passthrough=False)
            response.headers['Content-Length'] = file_size
            response.headers['Accept-Ranges'] = 'bytes'
            response.headers['Cache-Control'] = 'public, max-age=3600'
            return response
        
        # Parsear el rango solicitado
        match = re.search(r'bytes=(\d+)-(\d*)', range_header)
        if not match:
            return "Invalid Range header", 416
        
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else file_size - 1
        
        # Validar el rango
        if start >= file_size or end >= file_size or start > end:
            return "Range Not Satisfiable", 416
        
        # Calcular la longitud del contenido a enviar
        content_length = end - start + 1
        
        print(f"Sirviendo video con range: {filename} - bytes {start}-{end}/{file_size}")
        
        # Leer la porción del archivo solicitada
        def generate():
            with open(file_path, 'rb') as f:
                f.seek(start)
                remaining = content_length
                chunk_size = 8192  # 8KB chunks
                
                while remaining > 0:
                    chunk = f.read(min(chunk_size, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
        
        # Crear respuesta 206 Partial Content para iOS
        response = Response(generate(), 206, mimetype=mimetype, direct_passthrough=True)
        response.headers['Content-Range'] = f'bytes {start}-{end}/{file_size}'
        response.headers['Content-Length'] = content_length
        response.headers['Accept-Ranges'] = 'bytes'
        response.headers['Cache-Control'] = 'no-cache'
        # Headers adicionales para iOS
        response.headers['Connection'] = 'keep-alive'
        
        return response
        
    except Exception as e:
        print(f"Error sirviendo video {filename}: {e}")
        import traceback
        traceback.print_exc()
        return "Error al cargar el video", 500

@app.route('/watch/<path:filename>')
@login_required
def watch_video(filename):
    """Página para reproducir un video específico"""
    video_path = Path(VIDEOS_FOLDER) / filename
    if video_path.exists():
        return render_template('watch.html', video=filename)
    return "Video no encontrado", 404

if __name__ == '__main__':
    # Crear carpeta de videos si no existe
    Path(VIDEOS_FOLDER).mkdir(exist_ok=True)
    Path(THUMBNAILS_FOLDER).mkdir(parents=True, exist_ok=True)
    app.run(debug=True, host='0.0.0.0', port=5000)
