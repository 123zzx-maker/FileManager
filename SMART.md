# FileManager 智能查重

基于 123zzx-maker/FileManager 的 3e524f9。保留“操作”菜单里的原功能，新增独立的“智能查重”菜单。
建议 Windows 10/11、64 位 Python 3.11 或更高版本，确保能在终端运行 python。将项目解压到可写的短路径。双击 start-smart.cmd，首次启动会创建 .venv 并联网安装依赖。
手动运行时在项目根目录依次执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe bin\filemanager.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 课堂演示

解压单独的样例包。依次在三个页面选择对应子目录，点击“开始扫描”。单击行查看 A/B，首列勾选 B。扫描不会修改原文件。导出 Excel 可查看匹配清单、路径、阈值和跳过原因。

1. hash 目录。两个改过文件名的副本属于同一组，另一个大小相同的文件内容不同。再次扫描可观察缓存命中。按大小预筛选，再用最多四个线程分块计算 SHA-256。SQLite 缓存保存在配置的 DB_DIR 下的 smart.sqlite3。缓存依赖路径、文件标识、时间和大小，外部修改后如需强制重算可在退出软件后移走该缓存。节省空间是按副本逻辑大小估算，回收站清空前不会实际释放。
2. text 目录。默认 85%，可降低至 65% 对比。支持 TXT、MD、LOG、DOCX 正文与表格、可提取文字的 PDF。jieba 分词后过滤标点和常用停用词，再对本次文集计算 TF-IDF，归一化向量点积为余弦相似度。增删文档会影响分数。黄色表示预览中连续相同的片段，和分数是两种计算。只预览前 3000 字，单文件上限 32 MiB、正文 200 万字符。无 OCR，不识别旧版 DOC 或语义改写。
3. image 目录。默认 90%。取 64 位 pHash 结构分和 8×8 分区颜色分的较低值。尺寸或解码后的 RGBA 像素不同，最高为 99.99%。支持 JPG、PNG、BMP、WEBP。像素较多的一张列为 A。相似色和细节不同的图片仍可能得到高分，裁剪和旋转可能漏检。100% 也需人工核对。

## 文件处理

先导出报告，再确认选中的 B。移动限同一磁盘，同名跳过。回收站功能请在支持系统回收站的本地磁盘使用。操作前复核文件状态，哈希模式额外逐字节比对。若 B 同时是所勾选的其他行的 A，则保护该文件。处理后重新扫描。新页面不使用旧版还原记录。建议先用副本演示。

递归扫描，忽略符号链接和重复硬链接。文本和图片按文件对比较，最坏比较次数随文件数平方增长，建议分目录扫描。达到 5000 对后截断，结果并非全局最相似的 5000 对。停止请求会在当前读取或计算步骤结束后生效。

## 代码入口

- view/main_page.py 注册菜单，view/duplicate_view.py 复用同一套页面组件创建三个实例。
- core/duplicate_scan.py 负责遍历、进度、导出和文件处理。
- core/hash_duplicate.py、core/duplicate_cache.py 实现哈希分组和缓存。
- core/text_duplicate.py、core/image_duplicate.py 分别实现文本和图片算法。
- tests/test_smart.py 验证三种模式、文件变更保护、导出、移动和取消。回收站使用模拟调用。
