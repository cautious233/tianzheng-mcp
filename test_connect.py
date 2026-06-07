"""Test Tianzheng MCP connection"""
from src.utils import init_com, check_tarch
try:
    app = init_com()
    print("AutoCAD:", app.Name)
    print("文档:", app.ActiveDocument.Name)
    r = check_tarch()
    print("天正:", r)
except Exception as e:
    print("失败:", type(e).__name__, e)
