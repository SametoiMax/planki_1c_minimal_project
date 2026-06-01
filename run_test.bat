@echo off
python generate_drawing.py --input sample_request.json --output result.json
type result.json
pause
