"""把已获批的随机森林运行复现为可用于封桥签发的磨耗预测器。

模型不落盘 pickle：注册表保存 run_id、数据集校验和与算法参数，
需要预测时按固定种子重新拟合，结果与签发当时完全一致且可审计。
"""
from src.domain.algorithm import fit_forest


class ModelCache:
    """进程内按 (run_id, dataset_sha256) 缓存复现的森林，避免重复拟合。"""

    def __init__(self):
        self._forests = {}

    def predictor(self, model, rows, parameters):
        key = (str(model["run_id"]), model["dataset_sha256"])
        cached = self._forests.get(key)
        if cached is None:
            forest, _train, _test = fit_forest(rows, parameters)
            cached = forest
            self._forests[key] = forest
        return Predictor(cached)


class Predictor:
    def __init__(self, forest):
        self.forest = forest

    def __call__(self, axles, travel_mm, wet_hours, age_days):
        point = [[axles, travel_mm, wet_hours, age_days]]
        return float(self.forest.predict(point)[0])
