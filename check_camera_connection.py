"""Read only a bounded portion of the camera response; never consume an endless MJPEG stream."""
import json
import urllib.request

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:8765/", timeout=8) as response:
    data = response.read(4096)
    print(json.dumps({"status": response.status, "content_type": response.headers.get("Content-Type"), "bytes_checked": len(data), "jpeg_start": b"\xff\xd8" in data}), flush=True)
    is_page = "text/html" in response.headers.get("Content-Type", "")
    if is_page:
        page = data.decode("utf-8", errors="replace")
        print(json.dumps({"start_button": "수집 시작" in page, "stop_button": "수집 중지" in page}), flush=True)
if is_page:
    with opener.open("http://127.0.0.1:8765/api/collection", timeout=8) as response:
        print("COLLECTION_STATUS=" + response.read(8192).decode("utf-8"), flush=True)
    with opener.open("http://127.0.0.1:8765/video_feed", timeout=8) as response:
        data = response.read(4096)
        print(json.dumps({"video_status": response.status, "content_type": response.headers.get("Content-Type"), "bytes_checked": len(data), "jpeg_start": b"\xff\xd8" in data}), flush=True)
