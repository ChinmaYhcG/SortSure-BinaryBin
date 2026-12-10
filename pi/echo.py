import serial, time
s = serial.Serial('/dev/serial0', 115200, timeout=0.5)
time.sleep(0.2); s.reset_input_buffer()
N = 200; ok = lost = bad = 0; rtts = []
for i in range(N):
    msg = f"PING,{i:04d},SORTSURE"
    t0 = time.monotonic()
    s.write((msg + "\n").encode())
    line = s.readline().decode(errors="replace").strip()
    dt = (time.monotonic() - t0) * 1000
    if line == f"ECHO,{msg}": ok += 1; rtts.append(dt)
    elif line == "": lost += 1
    else: bad += 1; print("bad:", repr(line))
r = f"rtt ms min {min(rtts):.1f} avg {sum(rtts)/len(rtts):.1f} max {max(rtts):.1f}" if rtts else "no replies"
print(time.strftime("%Y-%m-%d %H:%M:%S"), f"sent {N} ok {ok} lost {lost} bad {bad} |", r, "|", "PASS" if ok == N else "FAIL")
