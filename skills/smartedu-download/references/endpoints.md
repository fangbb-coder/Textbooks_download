# 平台接口速查（basic.smartedu.cn）

全部为公开只读接口，无需鉴权。`basic.smartedu.cn` 的页面路由（如 `/tchMaterial`）对脚本请求返回 403（WAF），
不要直接抓页面 HTML，走下面的数据接口。

## 1. 教材总索引（检索用）

```
https://s-file-1.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/version/data_version.json
```

返回 `{"module_version":..., "urls":"<逗号分隔的 part_*.json URL>"}`，再逐个拉 part 文件（当前 4 个，约 3565 条教材记录）。

## 2. 单本教材详情（取 PDF 直链）

```
https://s-file-{1|2|3}.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/{contentId}.json
```

注意路径是 `ndrv2`（不是列表接口的 `ndrs`），且目录名是 `details`（复数）。写错会得到 403。

## 3. PDF 文件直链

详情 JSON 里 `ti_items[].ti_storages[]` 是文件 URL 数组，`.pdf` 那条就是原书：

```
https://r{1|2|3}-ndr-private.ykt.cbern.com.cn/edu_product/esp/assets/{contentId}.pkg/{ISBN}_{书名}_{年级}_{册次}_{出版社}_{时间戳}.pdf
```

`-ndr-private` 主机需要登录（401）。把主机名里的 `-ndr-private.` 换成 `-ndr.` 即为公开 CDN，
同一文件免登录直下（2026-11 实测：人教版四年级上册数学 15.0MB / 127 页）。

## 字段映射

教材记录用 `tag_list[]` 带维度标签，维度 ID 映射：

| tag_dimension_id | 含义 | 示例 |
|---|---|---|
| `zxxxd` | 学段 | 小学 / 初中 / 高中 |
| `zxxnj` | 年级 | 四年级 |
| `zxxcc` | 册次 | 上册 / 下册 |
| `zxxbb` | 版本 | 人教版 / 统编版 |
| `zxxxk` | 学科 | 数学 / 语文 / 英语 |

其它常用字段：`global_title.zh-CN`（书名）、`provider_list[].name`（出版社）、
`custom_properties.size`（字节数）、`status`（ONLINE / 已下架）、`resource_custom_properties.audit_status`。

## 坑

- 列表数据里**没有** PDF 直链，必须再拉一次 `details/{contentId}.json`。
- `status` 非 ONLINE 的条目（已下架）在网页端打不开，但详情接口与文件 CDN 仍可能可读——以实际下载结果为准。
- URL 里的书名是中文，下载前必须 URL-encode（脚本已处理）。
- **OSS 的 403 伪装成权限问题**：对象不存在时 OSS 返回 `AccessDenied`(403) 而不是 `NoSuchKey`(404)。所以「URL 拼错」和「需要登录」长得一模一样——看到 403/401 先怀疑文件名逐字对不对（尤其「义务」这类字），别急着判定需要登录。
- 文件名是从详情 JSON 的 `ti_storage` 原样取出的，**不要手打**；手打必错码点。

## 兜底：源 PDF 要登录时，用页面图合成

并非所有教材的源 PDF 都在公开 CDN 有副本。实测差异：

- 数学（人教版四上）源 PDF：公开 CDN 直接 200，**带文本层**。
- 英语 PEP（四上）源 PDF：私有主机 401、公开主机 403（OSS 对缺失 key 返回 AccessDenied）——
  但 `transcode/image/N.jpg` 页面图在公开主机是 200（1303×1842，约 154dpi，可印刷）。

页面图目录从详情 JSON 的 `ti_items[]` 里 `ti_storage` 含 `/transcode/image` 的那项取路径，
页数用 `meta_requirements` 的 `pagesize`。脚本已自动兜底：

```
download --id <contentId> --out <目录>          # 源 PDF 失败 → 自动合成
download --id <contentId> --no-image-fallback   # 不合成，只报错
```

合成用 PyMuPDF（缺省）；没有 PyMuPDF 时退回 PIL（`img.save(..., save_all=True)`）。
产物是 A4 图片版 PDF，**无文本层**（`get_text()` 为空），检索与出题需先 OCR。

## 不用浏览器也能定位详情接口

平台前端 JS 里直接写了接口拼接规则（2026-11 实测）：

```
https://basic.smartedu.cn/js/app-f332a344.js
```

其中可搜到 `"" + f + "/ndrv2/resources/tch_material/details/" + n + ".json"`，
基址 `f = "/" + serviceName.library`，配置里 `library: "zxx"`。
这是不用开浏览器、纯靠翻前端包定位接口的可靠路径（前端包 hash 会随发版变，先 `index.html` 里取当期值）。
