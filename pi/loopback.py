import serial, time, os, sys
s = serial.Serial('/dev/serial0', 115200, timeout=2)
s.reset_input_buffer()
msg = b'SORTSURE-LOOPBACK-123\n'
s.write(msg); s.flush(); time.sleep(0.1)
r1 = s.read(len(msg))
data = os.urandom(4096)
s.reset_input_buffer()
s.write(data); s.flush()
r2 = s.read(len(data))
ok = (r1 == msg) and (r2 == data)
print(time.strftime('%Y-%m-%d %H:%M:%S'), 'short:', r1, '| burst:', len(r2), '/ 4096 bytes match' if r2 == data else '/ 4096 MISMATCH', '|', 'PASS' if ok else 'FAIL')
