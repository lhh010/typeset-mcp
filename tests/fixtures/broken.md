---
title: 42
theme: futuristic
---

# 顶级标题

### 跳级标题

## 损坏的表

| 列一 | 列二 | 列三 |
|------|------|------|
| a | b |
| 1 | 2 | 3 | 4 |

## 断链与缺图

![](missing-image.png)

[断链](./no-such-file.md)

## 未闭合的代码块

```python
x = 1 + 2 + 3  # 这一行特别长，故意超过九十二个字符以触发 LONG_CODE_LINE 建议项 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
print(x)
