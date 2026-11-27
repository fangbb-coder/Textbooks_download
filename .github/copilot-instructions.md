# Copilot Instructions

本仓库提供 **国家中小学智慧教育平台电子教材检索与下载** 工具，位于 `skills/smartedu-download/`。

当用户要求下载/查找小学、初中、高中的电子教材、教科书、课本、教材 PDF 或备课资源时使用它。

## 使用方式

```bash
# 检索
python skills/smartedu-download/scripts/smartedu.py search --stage 小学 --grade 四年级 --subject 数学 --version 人教版 --volume 上册
# 下载
python skills/smartedu-download/scripts/smartedu.py download --id <contentId> --out "./教学资料"
```

## 规则

- 先确认版本信息（出版社+主编+册次），缺失就问用户。
- 检索后先把候选发给用户确认，确认后再下载。
- 下载后回报文件路径、大小、页数；脚本若提示「图片版（无文本层）」必须如实说明。

完整说明见 `README.md` 与 `AGENTS.md`。
