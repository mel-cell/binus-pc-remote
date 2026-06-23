from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from datetime import datetime
import requests
import os

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///pc_config.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
migrate = Migrate(app, db)


class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100))
    wol_server = db.Column(db.String(255), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    pcs = db.relationship('PC', backref='room', lazy='dynamic', cascade='all, delete-orphan')

    def __repr__(self):
        return f'<Room {self.code}>'


class PC(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    hostname = db.Column(db.String(100))
    mac_address = db.Column(db.String(17), nullable=False)
    ip_address = db.Column(db.String(15), default='')
    status = db.Column(db.String(20), default='offline')
    room_id = db.Column(db.Integer, db.ForeignKey('room.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<PC {self.mac_address}>'


@app.route('/')
def index():
    rooms = Room.query.all()
    return render_template('index.html', rooms=rooms)


@app.route('/room/new', methods=['GET', 'POST'])
def room_new():
    if request.method == 'POST':
        code = request.form['code'].strip().upper()
        name = request.form['name'].strip()
        wol_server = request.form['wol_server'].strip()

        if Room.query.filter_by(code=code).first():
            flash(f'Room {code} already exists!', 'error')
            return render_template('room_form.html')

        room = Room(code=code, name=name, wol_server=wol_server or f'http://10.39.{code[1:3]}.33:5000')
        db.session.add(room)
        db.session.commit()
        flash(f'Room {code} created!', 'success')
        return redirect(url_for('index'))

    return render_template('room_form.html')


@app.route('/room/<int:room_id>/edit', methods=['GET', 'POST'])
def room_edit(room_id):
    room = Room.query.get_or_404(room_id)
    if request.method == 'POST':
        room.code = request.form['code'].strip().upper()
        room.name = request.form['name'].strip()
        room.wol_server = request.form['wol_server'].strip()
        db.session.commit()
        flash('Room updated!', 'success')
        return redirect(url_for('index'))
    return render_template('room_form.html', room=room)


@app.route('/room/<int:room_id>/delete', methods=['POST'])
def room_delete(room_id):
    room = Room.query.get_or_404(room_id)
    db.session.delete(room)
    db.session.commit()
    flash(f'Room {room.code} deleted!', 'success')
    return redirect(url_for('index'))


@app.route('/room/<int:room_id>')
def room_detail(room_id):
    room = Room.query.get_or_404(room_id)
    return render_template('room_detail.html', room=room)


@app.route('/pc/new/<int:room_id>', methods=['GET', 'POST'])
def pc_new(room_id):
    room = Room.query.get_or_404(room_id)
    if request.method == 'POST':
        mac = request.form['mac_address'].strip().upper()
        hostname = request.form['hostname'].strip()
        ip = request.form['ip_address'].strip()

        pc = PC(mac_address=mac, hostname=hostname, ip_address=ip, room_id=room.id)
        db.session.add(pc)
        db.session.commit()
        flash(f'PC {mac} added to {room.code}!', 'success')
        return redirect(url_for('room_detail', room_id=room.id))

    return render_template('pc_form.html', room=room)


@app.route('/pc/<int:pc_id>/edit', methods=['GET', 'POST'])
def pc_edit(pc_id):
    pc = PC.query.get_or_404(pc_id)
    if request.method == 'POST':
        pc.mac_address = request.form['mac_address'].strip().upper()
        pc.hostname = request.form['hostname'].strip()
        pc.ip_address = request.form['ip_address'].strip()
        db.session.commit()
        flash('PC updated!', 'success')
        return redirect(url_for('room_detail', room_id=pc.room_id))
    return render_template('pc_form.html', pc=pc)


@app.route('/pc/<int:pc_id>/delete', methods=['POST'])
def pc_delete(pc_id):
    pc = PC.query.get_or_404(pc_id)
    room_id = pc.room_id
    db.session.delete(pc)
    db.session.commit()
    flash('PC deleted!', 'success')
    return redirect(url_for('room_detail', room_id=room_id))


@app.route('/api/rooms')
def api_rooms():
    rooms = Room.query.all()
    return jsonify([{
        'id': r.id,
        'code': r.code,
        'name': r.name,
        'pc_count': r.pcs.count()
    } for r in rooms])


@app.route('/api/room/<int:room_id>/pcs')
def api_room_pcs(room_id):
    room = Room.query.get_or_404(room_id)
    pcs = room.pcs.all()
    return jsonify([{
        'id': p.id,
        'hostname': p.hostname,
        'mac_address': p.mac_address,
        'ip_address': p.ip_address,
        'status': p.status
    } for p in pcs])


@app.route('/wake/<int:room_id>')
def wake_room(room_id):
    room = Room.query.get_or_404(room_id)
    pcs = room.pcs.all()
    results = []

    for pc in pcs:
        try:
            url = f'{room.wol_server}/wake?mac={pc.mac_address}'
            requests.get(url, timeout=2)
            results.append({'mac': pc.mac_address, 'status': 'sent'})
        except Exception as e:
            results.append({'mac': pc.mac_address, 'status': 'error', 'error': str(e)})

    if request.headers.get('Accept') == 'application/json':
        return jsonify({'room': room.code, 'results': results})
    flash(f'WOL signal sent to {room.code} ({len(results)} PCs)', 'info')
    return redirect(url_for('room_detail', room_id=room.id))


@app.route('/wake-all')
def wake_all():
    rooms = Room.query.all()
    total = 0
    for room in rooms:
        pcs = room.pcs.all()
        for pc in pcs:
            try:
                url = f'{room.wol_server}/wake?mac={pc.mac_address}'
                requests.get(url, timeout=1)
                total += 1
            except Exception:
                pass
    flash(f'WOL sent to all rooms ({total} PCs)', 'info')
    return redirect(url_for('index'))


def seed_data():
    if Room.query.first() is not None:
        return

    rooms_data = {
        'R0407': {'wol': 'http://10.39.36.33:5000'},
        'R0215': {'wol': 'http://10.39.25.33:5000'},
        'R0214': {'wol': 'http://10.39.24.33:5000'},
        'R0201': {'wol': 'http://10.39.11.55:5000'},
        'R0206': {'wol': 'http://10.39.14.14:5000'},
        'R0213': {'wol': 'http://10.39.11.55:5000'},
        'R0101': {'wol': 'http://10.39.11.55:5000'},
    }

    macs_by_room = {
        'R0407': ['AC:B4:80:31:9D:48', 'AC:B4:80:31:9B:9B', 'AC:B4:80:30:C9:9F', 'AC:B4:80:30:C8:AA',
                  'AC:B4:80:31:9E:0B', 'AC:B4:80:31:9E:2F', 'AC:B4:80:31:93:54', 'AC:B4:80:31:9E:42',
                  'AC:B4:80:30:C8:E4', 'AC:B4:80:31:9B:D9', 'AC:B4:80:31:93:68', 'AC:B4:80:31:93:D9',
                  'AC:B4:80:30:C8:EC', 'AC:B4:80:30:C8:F3', 'AC:B4:80:31:9B:DE', 'AC:B4:80:31:9B:66',
                  'AC:B4:80:30:C9:14', 'AC:B4:80:30:C9:74', 'AC:B4:80:31:92:C0', 'AC:B4:80:30:83:E5',
                  'AC:B4:80:31:93:CA', 'AC:B4:80:31:92:0B', 'AC:B4:80:31:9C:1D', 'AC:B4:80:31:94:66',
                  'AC:B4:80:30:CD:A6', 'AC:B4:80:30:C9:CF', 'AC:B4:80:31:9C:CE', 'AC:B4:80:30:C9:E3',
                  'AC:B4:80:30:CD:32', 'AC:B4:80:30:CA:04', 'AC:B4:80:31:93:F2'],
        'R0215': ['30:13:8B:65:A7:80', '30:13:8B:65:A3:D0', '30:13:8B:65:A7:65', '30:13:8B:65:A8:C1',
                  '30:13:8B:65:A8:EF', '30:13:8B:65:AD:B8', '30:13:8B:65:A9:28', '30:13:8B:65:A7:61',
                  '30:13:8B:65:A9:10', '30:13:8B:65:A6:C0', '30:13:8B:65:A7:2A', '30:13:8B:65:A6:B0',
                  '30:13:8B:65:A6:86', '30:13:8B:65:A7:D8', '30:13:8B:65:A8:22', '30:13:8B:65:A6:C8',
                  '30:13:8B:65:A6:A8', '30:13:8B:65:A6:32', '30:13:8B:65:A4:38', '30:13:8B:65:A4:0A',
                  '30:13:8B:65:AD:DC', '30:13:8B:65:A6:CC', '30:13:8B:65:4E:8F', '30:13:8B:65:A4:F5',
                  '30:13:8B:65:A6:7C', '30:13:8B:65:A5:77', '30:13:8B:65:A7:CB', '30:13:8B:65:A7:DD',
                  '30:13:8B:65:A5:67', '30:13:8B:65:A2:F6', '30:13:8B:65:A5:8E'],
        'R0214': ['E0:73:E7:28:9E:8D', 'E0:73:E7:28:9D:78', 'E0:73:E7:28:9D:8C', 'E0:73:E7:28:9D:9E',
                  'E0:73:E7:28:9D:E5', 'E0:73:E7:28:9C:69', 'E0:73:E7:28:9D:5B', 'E0:73:E7:28:9D:5C',
                  'E0:73:E7:28:9C:77', 'E0:73:E7:28:9D:E3', 'E0:73:E7:28:9E:24', 'E0:73:E7:28:9D:5F',
                  'E0:73:E7:28:9D:4C', 'E0:73:E7:28:9D:66', 'E0:73:E7:28:9D:95', 'E0:73:E7:28:9D:6F',
                  'E0:73:E7:28:9D:C4', 'E0:73:E7:28:9D:8F', 'E0:73:E7:28:9F:2F', 'E0:73:E7:28:9E:8B',
                  'E0:73:E7:28:9D:B6', 'E0:73:E7:28:9F:27', 'E0:73:E7:28:9B:1D', 'E0:73:E7:28:9D:9A',
                  'E0:73:E7:28:9E:8C', 'E0:73:E7:28:9D:52', 'E0:73:E7:28:9D:68', 'E0:73:E7:28:9D:D6',
                  'E0:73:E7:28:9F:2B', 'E0:73:E7:28:9C:78', 'E0:73:E7:28:9F:2C'],
        'R0201': ['C8:53:09:26:D5:3F'],
        'R0206': ['C8:53:09:26:D3:3A'],
        'R0213': ['C8:53:09:26:D4:10'],
        'R0101': ['30:13:8B:65:A6:FF'],
    }

    for code, info in rooms_data.items():
        room = Room(code=code, name=f'Room {code}', wol_server=info['wol'])
        db.session.add(room)
        db.session.flush()
        for mac in macs_by_room.get(code, []):
            db.session.add(PC(mac_address=mac, hostname=f'PC-{mac[-8:].replace(":", "")}', room_id=room.id))

    db.session.commit()
    print('Database seeded with existing configuration!')


with app.app_context():
    db.create_all()
    seed_data()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
