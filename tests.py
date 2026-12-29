import ast
src=open('app.pyw',encoding='utf-8').read(); ast.parse(src)
for x in ['APPDATA','8765','/blink','colour_data_v2','bright_value_v2','temp_value_v2','switch_led','work_mode','AleievPlay','127.0.0.1']:
    assert x in src, x
print('10 tests ok')
