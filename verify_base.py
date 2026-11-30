#!/usr/bin/env python3
"""Verify the base commit behavior for image_compression_options."""

import sys
sys.path.insert(0, 'src')

# Check if the base commit (ff5d53a) has image_compression_options
import aspose_pdf.optimization as opt

# Check OptimizationOptions class
opts = opt.OptimizationOptions()
print(f"OptimizationOptions has image_compression_options attr: {hasattr(opts, 'image_compression_options')}")
if hasattr(opts, 'image_compression_options'):
    print(f"Default value: {opts.image_compression_options}")

# Check if we can set it to None
try:
    opts2 = opt.OptimizationOptions(image_compression_options=None)
    print(f"After setting None: {opts2.image_compression_options}")
except Exception as e:
    print(f"Error: {e}")
