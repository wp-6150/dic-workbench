set -e
B=http://127.0.0.1:8000
PY=".venv/Scripts/python.exe"
echo "① 跳步：没确认相机就做单目标定（应 409）"
curl -s -o /dev/null -w '   HTTP %{http_code}\n' -X POST $B/api/calib/lab-0001/mono -H 'Content-Type: application/json' -d '{"side":"L","fx":1000}'
echo "② 获取相机（两台）"
curl -s -X POST $B/api/calib/lab-0001/cameras -H 'Content-Type: application/json' \
  -d '{"cameras":[{"side":"L","index":1,"w":2592,"h":1944},{"side":"R","index":2,"w":2592,"h":1944}]}'
echo
echo "③ 只标左相机就试双目标定（应 409）"
curl -s -X POST $B/api/calib/lab-0001/mono -H 'Content-Type: application/json' -d '{"side":"L","fx":2010.5,"fy":2011.2,"cx":1290,"cy":968,"rms":0.24}' > /dev/null
curl -s -o /dev/null -w '   HTTP %{http_code}\n' -X POST $B/api/calib/lab-0001/stereo -H 'Content-Type: application/json' -d '{"baseline_mm":168}'
echo "④ 两台都标完，再做双目标定"
curl -s -X POST $B/api/calib/lab-0001/mono -H 'Content-Type: application/json' -d '{"side":"R","fx":2008.9,"fy":2009.4,"cx":1284,"cy":972,"rms":0.26}' > /dev/null
curl -s -X POST $B/api/calib/lab-0001/stereo -H 'Content-Type: application/json' -d '{"R":"单位阵(近似)","t":"(-168.2, 0.4, 1.1) mm","baseline_mm":168.2,"rms":0.31}'
echo
echo "⑤ 状态查询"
curl -s $B/api/calib/lab-0001 -o .scratch/calib.json
PYTHONIOENCODING=utf-8 $PY -c "import json;d=json.load(open('.scratch/calib.json',encoding='utf-8'));print('   done=',d['done']);print('   段数=',len(d['items']),[ (i['stage'],i['side']) for i in d['items']])"
