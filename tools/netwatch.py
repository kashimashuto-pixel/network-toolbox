#!/usr/bin/env python3
"""TCP疎通を定期測定してJSON LinesまたはCSVへ記録する。"""
import argparse, csv, datetime, json, socket, sys, time

def main():
    p=argparse.ArgumentParser(description="複数TCPポートを定期監視して記録します。",
        epilog="実行例: netwatch db.example.com --ports 5432,443 --interval 5 --output /work/result.jsonl")
    p.add_argument("host"); p.add_argument("--ports",default="80,443"); p.add_argument("--interval",type=float,default=5)
    p.add_argument("--count",type=int,default=0,help="0は停止されるまで継続"); p.add_argument("--timeout",type=float,default=3)
    p.add_argument("--output"); p.add_argument("--format",choices=["jsonl","csv"],default="jsonl")
    if len(sys.argv)==1: p.print_help(); return 0
    a=p.parse_args()
    ports=sorted({int(x) for x in a.ports.split(",")}); iteration=0; handle=open(a.output,"a",encoding="utf-8",newline="") if a.output else None
    writer=csv.DictWriter(handle,fieldnames=["timestamp","host","port","success","elapsed_ms","error"]) if handle and a.format=="csv" else None
    if writer and handle.tell()==0: writer.writeheader()
    try:
        while not a.count or iteration<a.count:
            for port in ports:
                started=time.perf_counter(); error=""
                try:
                    with socket.create_connection((a.host,port),timeout=a.timeout): pass
                    success=True
                except Exception as exc: success=False; error=f"{type(exc).__name__}: {exc}"
                row={"timestamp":datetime.datetime.now(datetime.timezone.utc).isoformat(),"host":a.host,"port":port,"success":success,"elapsed_ms":round((time.perf_counter()-started)*1000,2),"error":error}
                print(json.dumps(row,ensure_ascii=False),flush=True)
                if handle:
                    (writer.writerow(row) if writer else handle.write(json.dumps(row,ensure_ascii=False)+"\n")); handle.flush()
            iteration+=1
            if not a.count or iteration<a.count: time.sleep(a.interval)
    except KeyboardInterrupt: pass
    finally:
        if handle: handle.close()
    return 0
if __name__=="__main__": raise SystemExit(main())
