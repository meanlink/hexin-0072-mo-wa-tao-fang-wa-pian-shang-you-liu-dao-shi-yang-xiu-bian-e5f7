# 墨瓦 · 陶仿瓦片上釉流道试样修边

福湾陶作课在缩比瓦面上练读两头的模拟釉道曲线。旧记录只留同色结果，不容易分辨流道相接还是接缝断阶，也曾将同色异片的修边样签混用。墨瓦保留瓦片编号、沟号、分端观测、修边记录和复描结果。项目仅使用合成曲线。

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18501/health
docker compose exec -T backend python -m scripts.seed_demo
```

网关 18501、API 19501、数据库 18001。查看 `/openapi.json`。账号为 admin、operator、viewer，密码为账号加 `-hexin-demo`。通过 `POST /auth/login` 取得 JWT。操作员登记流道和修边，管理员独立归验，旁观者查询。

## 窑批与对照片标定（开窑送评）

开窑后先送本窑**对照片**（`TILE-K7` 一号槽，标定端差 **0.30 mm**），再送同窑六片**试样**；对照片与试样都走原来的开槽路径（`POST /tile-catalog/{code}/trials` → `/profiles` 登记近远六点 → `/assess` 送评），创建 trial 时带同一个窑批号 `kiln_batch_no`（也接受 `kiln_batch`、`batch_no`、`kilnBatchNo` 等别名）。

- 对照片出判分后，系统按 `标定端差 0.30 − 对照片原始端差` 得到本窑读数涨落修正 `calibration_offset_mm`；每片试样的**实际端差** `actual_gap_mm = 原始端差 + offset`，曲线也按同一修正平移远端后再进六维 Isomap+kNN。结论只跟校准后的实际端差与形状一致，同一片样换窑批、读数整体涨落时结论不变。
- 对照片尚未完成标定的窑批，其试样 `POST /assess` 直接返回 `409`（不入队、不产生结论），因此不可能在对照片到达前被判合格；worker 侧还有同样的双保险。
- 判分落库时快照所用对照片、原始端差、修正量与实际端差（`flow_predictions` 新列）。晚到的对照片记录只写它自己的判分行，**不会**回改既有结论，也不会改动已下的修边单（`trimming_notes` 仍引用原 revision 判分）。
- 同一 revision 重复送评/重复作业幂等：已有判分只回放，`重试不能新增结论`；`POST /groove-trials/{id}` 查样返回原始近远读数 `scans`、`reports`（含 `actual_gap_mm` 与标定快照）以及 `reference`（用过的对照片 trial 与其原始读数）。
- `GET /kiln-batches/{batch_no}`（别名 `/kiln-batch/{batch_no}`）一次返回整窑对照片与全部试样的状态、实际端差与汇总；`GET /kiln-batches` 列出全部窑批。同一窑七片送评后数秒内全部可见（实测六试样+对照片波次约 0.4–1.6 s）。


1. 08:10 打开 `/tile-catalog/TILE-J2`，一号槽允许 0.45 mm 的端点差。
2. POST `/tile-catalog/TILE-J2/trials` 开 `channel=1`，向 `/groove-trials/{id}/profiles` 登记近、远扫描各六点。
3. 用 `/assess` 送评。sample 展示近端 5.0 mm、远端 6.7 mm，断阶待修。
4. 09:00 在 `/trim` 填本片 `TILE-J2` 与修边样签 `TRIM-2`。`TILE-K7` 对照片的签报无法记入。
5. 复现同槽修订两端。5.0 mm 与 5.14 mm 的组合加入合格型。
6. 管理员独立通过 `/archive` 归样并保留历次结果。

对两段端点差、均值差、斜率和波动构成六维表示，使用 Isomap 两维流形和在嵌入空间的 k 近邻分类。48 条合成参考，模型判定和实际端高差同时成立可归样。服务为 Nginx、FastAPI、worker、PostgreSQL、Redis，领域状态和约束见 SQL 与 `backend/domain`。可在 db、redis 就绪后单独运行 `uvicorn main:app` 和 `python -m core.queue_worker`。环境见 `.env.example`。MIT License。
