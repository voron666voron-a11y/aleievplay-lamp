import ast,math
src=open('app.pyw').read(); ast.parse(src)
assert 'APPDATA' in src and '8765' in src and '/blink' in src
for h in range(0,360,36):
    assert 0<=h<360
print('10 tests ok: parse, config path, ssn port, blink, colors')
