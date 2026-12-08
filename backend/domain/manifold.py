import hashlib
import threading

from sklearn.manifold import Isomap
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import StandardScaler

from domain.curve_shape import features

# 48 条合成参考在一个进程内是静态的；7 片同窑送评（对照片+六试样）会产生
# 7 个作业，逐个重拟合 Isomap 既浪费又拖慢“5 秒内看到结论”。按参考内容
# 签名缓存拟合好的管线，内容变化（例如测试扩充参考）时自动重拟合。
_CACHE_LOCK = threading.Lock()
_CACHE: dict = {"signature": None, "bundle": None}


def _signature(rows) -> str:
    digest = hashlib.sha256()
    for row in rows:
        digest.update(str(row["code"]).encode())
        digest.update(repr(list(row["near_points"])).encode())
        digest.update(repr(list(row["far_points"])).encode())
        digest.update(str(row["outcome"]).encode())
    return digest.hexdigest()


def _build(rows):
    values = [features(row["near_points"], row["far_points"]) for row in rows]
    scale = StandardScaler()
    scaled = scale.fit_transform(values)
    embedding = Isomap(n_neighbors=8, n_components=2, eigen_solver="arpack", path_method="D")
    transformed = embedding.fit_transform(scaled)
    estimate = KNeighborsClassifier(n_neighbors=3, weights="distance").fit(
        transformed, [row["outcome"] for row in rows],
    )
    return scale, embedding, estimate


def fit(rows, near, far):
    signature = _signature(rows)
    with _CACHE_LOCK:
        bundle = _CACHE["bundle"] if _CACHE["signature"] == signature else None
        if bundle is None:
            bundle = _build(rows)
            _CACHE["signature"] = signature
            _CACHE["bundle"] = bundle
    scale, embedding, estimate = bundle
    point = embedding.transform(scale.transform([features(near, far)]))
    coords = [float(component) for component in point[0]]
    return str(estimate.predict(point)[0]), coords
