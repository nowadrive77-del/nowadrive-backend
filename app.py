import os
import asyncio
from flask import Flask, request, jsonify, send_file
from telethon import TelegramClient
from telethon.sessions import StringSession
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import pymysql

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///files.db')
app.config['UPLOAD_FOLDER'] = '/tmp/'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

API_ID = int(os.environ.get('API_ID'))
API_HASH = os.environ.get('API_HASH')
CHANNEL_ID = int(os.environ.get('CHANNEL_ID'))
SESSION_STR = os.environ.get('TG_SESSION_STRING')

client = TelegramClient(StringSession(SESSION_STR), API_ID, API_HASH)

class FileRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(300), nullable=False)
    message_id = db.Column(db.Integer, nullable=False)
    size = db.Column(db.Integer)
    mime_type = db.Column(db.String(100))
    upload_date = db.Column(db.DateTime, default=datetime.utcnow)

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

@app.before_request
def ensure_connected():
    if not client.is_connected():
        loop.run_until_complete(client.connect())

@app.route('/api/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        return jsonify({'ok': False, 'error': 'No file'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'ok': False, 'error': 'Empty filename'}), 400

    path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
    file.save(path)

    try:
        message = loop.run_until_complete(client.send_file(CHANNEL_ID, path, caption=file.filename))
        msg_id = message.id
    except Exception as e:
        if os.path.exists(path):
            os.remove(path)
        return jsonify({'ok': False, 'error': str(e)}), 500

    size = os.path.getsize(path)
    record = FileRecord(
        filename=file.filename,
        message_id=msg_id,
        size=size,
        mime_type=file.content_type
    )
    db.session.add(record)
    db.session.commit()
    os.remove(path)
    return jsonify({'ok': True, 'message': 'Uploaded', 'id': record.id})

@app.route('/api/download/<int:file_id>')
def download(file_id):
    record = FileRecord.query.get_or_404(file_id)
    dest = os.path.join(app.config['UPLOAD_FOLDER'], record.filename)

    msg = loop.run_until_complete(client.get_messages(CHANNEL_ID, ids=record.message_id))
    if not msg or not msg.file:
        return jsonify({'ok': False, 'error': 'File not found'}), 404

    loop.run_until_complete(client.download_media(msg, dest))
    return send_file(dest, as_attachment=True, download_name=record.filename)

@app.route('/api/files')
def list_files():
    files = FileRecord.query.order_by(FileRecord.upload_date.desc()).all()
    return jsonify([{
        'id': f.id,
        'filename': f.filename,
        'size': f.size,
        'mime_type': f.mime_type,
        'upload_date': f.upload_date.isoformat()
    } for f in files])

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))