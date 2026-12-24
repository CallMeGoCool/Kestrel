import unittest

from app.services.comfyui_workflows import build_flux2_klein_workflow


class Flux2KleinWorkflowTests(unittest.TestCase):
    def build(self, **overrides):
        values = {
            "unet_name": "flux-2-klein-4b-Q5_K_M.gguf",
            "clip_name": "Qwen3-4B-Q4_K_M.gguf",
            "vae_name": "flux2-vae.safetensors",
            "prompt": "A mountain landscape",
            "negative_prompt": "blurry",
            "width": 1024,
            "height": 1024,
            "steps": 4,
            "seed": 123,
        }
        values.update(overrides)
        return build_flux2_klein_workflow(**values)

    def test_builds_gguf_flux2_graph_without_applying_a_lora(self):
        graph = self.build()
        self.assertEqual(graph["1"]["class_type"], "UnetLoaderGGUF")
        self.assertEqual(graph["1"]["inputs"]["unet_name"], "flux-2-klein-4b-Q5_K_M.gguf")
        self.assertEqual(graph["2"]["class_type"], "CLIPLoaderGGUF")
        self.assertEqual(graph["2"]["inputs"]["type"], "flux2")
        self.assertEqual(graph["3"]["inputs"]["vae_name"], "flux2-vae.safetensors")
        self.assertNotIn("LoraLoaderModelOnly", {node["class_type"] for node in graph.values()})
        self.assertEqual(graph["7"]["inputs"]["cfg"], 1.0)
        self.assertEqual(graph["7"]["inputs"]["steps"], 4)
        self.assertEqual(graph["7"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(graph["7"]["inputs"]["scheduler"], "simple")
        self.assertEqual(graph["9"]["class_type"], "SaveImage")

    def test_adds_lora_only_when_explicitly_selected(self):
        graph = self.build(lora_name="party_time_v2.1_klein4b.safetensors", lora_strength=0.75)
        self.assertEqual(graph["7"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(graph["7"]["inputs"]["lora_name"], "party_time_v2.1_klein4b.safetensors")
        self.assertEqual(graph["7"]["inputs"]["strength_model"], 0.75)
        self.assertEqual(graph["8"]["inputs"]["model"], ["7", 0])
        self.assertEqual(graph["10"]["class_type"], "SaveImage")


if __name__ == "__main__":
    unittest.main()
