"""Build UNTRAINED MobileNetV2 .tflite files for Phase 5.1 timing only.
Weights are random: outputs are meaningless. Only speed is measured.
Outputs: mnv2_{160,224}_{f32,int8}.tflite, 5 outputs (WET DRY METAL EMPTY OTHER)."""
import numpy as np
import tensorflow as tf

for size in (160, 224):
    m = tf.keras.applications.MobileNetV2(input_shape=(size, size, 3), weights=None, classes=5)
    conv = tf.lite.TFLiteConverter.from_keras_model(m)
    open(f"mnv2_{size}_f32.tflite", "wb").write(conv.convert())

    def rep():
        for _ in range(20):
            yield [np.random.rand(1, size, size, 3).astype(np.float32)]
    conv = tf.lite.TFLiteConverter.from_keras_model(m)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.representative_dataset = rep
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    conv.inference_input_type = tf.uint8
    conv.inference_output_type = tf.uint8
    open(f"mnv2_{size}_int8.tflite", "wb").write(conv.convert())
    print("built", size)
