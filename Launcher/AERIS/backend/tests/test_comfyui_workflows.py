import unittest

from app.services.comfyui_workflows import build_flux2_klein_workflow, build_flux2_klein_img2img_workflow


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
        self.assertEqual(graph["9"]["class_type"], "PreviewImage")

    def test_adds_lora_only_when_explicitly_selected(self):
        graph = self.build(lora_name="party_time_v2.1_klein4b.safetensors", lora_strength=0.75)
        self.assertEqual(graph["7"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(graph["7"]["inputs"]["lora_name"], "party_time_v2.1_klein4b.safetensors")
        self.assertEqual(graph["7"]["inputs"]["strength_model"], 0.75)
        self.assertEqual(graph["8"]["inputs"]["model"], ["7", 0])
        self.assertEqual(graph["10"]["class_type"], "PreviewImage")


    def test_builds_image_to_image_graph_with_reference_and_strength(self):
        graph = build_flux2_klein_img2img_workflow(
            unet_name="flux-2-klein-4b-Q5_K_M.gguf",
            clip_name="Qwen3-4B-Q4_K_M.gguf",
            vae_name="flux2-vae.safetensors",
            prompt="Keep the subject, replace the background with a forest.",
            image_name="aeris-reference.png",
            width=768,
            height=640,
            steps=8,
            seed=42,
            denoise=0.35,
        )
        self.assertEqual(graph["5"]["class_type"], "CLIPTextEncode")
        self.assertEqual(graph["5"]["inputs"]["text"], "")
        self.assertEqual(graph["6"]["class_type"], "LoadImage")
        self.assertEqual(graph["6"]["inputs"]["image"], "aeris-reference.png")
        self.assertEqual(graph["7"]["class_type"], "ImageScale")
        self.assertEqual(graph["7"]["inputs"]["width"], 768)
        self.assertEqual(graph["8"]["class_type"], "VAEEncode")
        self.assertEqual(graph["9"]["class_type"], "KSampler")
        self.assertEqual(graph["9"]["inputs"]["latent_image"], ["8", 0])
        self.assertEqual(graph["9"]["inputs"]["denoise"], 0.35)
        self.assertEqual(graph["11"]["class_type"], "PreviewImage")

    def test_image_to_image_lora_does_not_overwrite_latent_nodes(self):
        graph = build_flux2_klein_img2img_workflow(
            unet_name="flux-2-klein-4b-Q5_K_M.gguf",
            clip_name="Qwen3-4B-Q4_K_M.gguf",
            vae_name="flux2-vae.safetensors",
            prompt="Edit",
            image_name="reference.png",
            width=768,
            height=768,
            steps=8,
            seed=42,
            denoise=0.5,
            lora_name="optional.safetensors",
        )
        self.assertEqual(graph["8"]["class_type"], "VAEEncode")
        self.assertEqual(graph["9"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(graph["10"]["inputs"]["model"], ["9", 0])
        self.assertEqual(graph["10"]["inputs"]["latent_image"], ["8", 0])
        self.assertEqual(graph["12"]["class_type"], "PreviewImage")


if __name__ == "__main__":
    unittest.main()
