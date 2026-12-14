from typing import Any

from niriksh_edge.runtime.base import InferenceRuntime


class PyTorchRuntime(InferenceRuntime):
    def load(self, model_path: str):
        try:
            import torch
        except ImportError as exc:
            raise RuntimeError("PyTorch is not installed") from exc
        self.model = torch.jit.load(model_path).eval()

    def infer(self, input_data: Any):
        return self.model(input_data)


class ONNXRuntime(InferenceRuntime):
    def load(self, model_path: str):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise RuntimeError("onnxruntime is not installed") from exc
        self.session = ort.InferenceSession(
            model_path, providers=["CPUExecutionProvider"]
        )

    def infer(self, input_data: Any):
        return self.session.run(None, {self.session.get_inputs()[0].name: input_data})


class QualcommQNNRuntime(ONNXRuntime):
    def load(self, model_path: str):
        import os

        import onnxruntime as ort

        if "QNNExecutionProvider" not in ort.get_available_providers():
            raise RuntimeError(
                "QNN provider unavailable. Install the target ONNX Runtime QNN build."
            )
        backend = os.getenv("NIRIKSH_QNN_HTP")
        if not backend or not os.path.isfile(backend):
            raise RuntimeError("Set NIRIKSH_QNN_HTP to the device HTP library")
        options = ort.SessionOptions()
        options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
        self.session = ort.InferenceSession(
            model_path,
            sess_options=options,
            providers=[("QNNExecutionProvider", {"backend_path": backend})],
        )
        self.session.disable_fallback()
        if self.session.get_providers()[0] != "QNNExecutionProvider":
            raise RuntimeError("QNN provider was not selected")
