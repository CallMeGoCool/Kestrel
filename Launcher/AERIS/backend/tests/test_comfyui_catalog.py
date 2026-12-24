import unittest

from app.api.comfyui import _combo_choices, _model_catalog_response


class ComfyUIModelCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            "CheckpointLoaderSimple": {
                "input": {"required": {"ckpt_name": [["sdxl-base.safetensors"]]}}
            },
            "UnetLoaderGGUF": {
                "input": {"required": {"unet_name": [["flux-2-klein-4b-Q5_K_M.gguf"]]}}
            },
            "CLIPLoaderGGUF": {
                "input": {"required": {
                    "clip_name": [["Qwen3-4B-Q4_K_M.gguf"]],
                    "type": [["sd3", "flux2"]],
                }}
            },
            "VAELoader": {
                "input": {"required": {"vae_name": [["flux2-vae.safetensors"]]}}
            },
            "LoraLoaderModelOnly": {
                "input": {"required": {"lora_name": [["optional-style.safetensors"]]}}
            },
            "CLIPTextEncode": {},
            "EmptyFlux2LatentImage": {},
            "KSampler": {},
            "VAEDecode": {},
            "SaveImage": {},
        }

    def test_extracts_combo_values_from_comfy_node_schema(self):
        self.assertEqual(
            _combo_choices(self.catalog, "CLIPLoaderGGUF", "type"),
            ["sd3", "flux2"],
        )
        self.assertEqual(
            _combo_choices(self.catalog, "UnetLoaderGGUF", "unet_name"),
            ["flux-2-klein-4b-Q5_K_M.gguf"],
        )

    def test_marks_flux2_klein_ready_and_keeps_checkpoint_compatibility(self):
        result = _model_catalog_response(self.catalog)
        flux = result["architectures"]["flux2_klein_gguf"]
        self.assertTrue(flux["ready"])
        self.assertEqual(result["checkpoints"], ["sdxl-base.safetensors"])
        self.assertEqual(flux["loras"], ["optional-style.safetensors"])
        self.assertEqual(flux["defaults"]["steps"], 4)
        self.assertEqual(flux["defaults"]["cfg"], 1.0)

    def test_reports_missing_components_without_claiming_readiness(self):
        incomplete = {
            "UnetLoaderGGUF": self.catalog["UnetLoaderGGUF"],
            "CLIPLoaderGGUF": self.catalog["CLIPLoaderGGUF"],
        }
        result = _model_catalog_response(incomplete)
        flux = result["architectures"]["flux2_klein_gguf"]
        self.assertFalse(flux["ready"])
        self.assertIn("VAELoader", flux["missing_nodes"])
        self.assertIn("FLUX.2 VAE", flux["missing_components"])


if __name__ == "__main__":
    unittest.main()
