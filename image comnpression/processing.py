import numpy as np
from PIL import Image
from sklearn.cluster import KMeans

# Configurable number of color clusters
k = 20

# Read image into NumPy array
image = Image.open("IMG_0719.jpeg").convert("RGB")
arr = np.array(image)

# Reshape into rows of RGB values
pixels = arr.reshape(-1, 3)

# Run K-Means clustering
kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
kmeans.fit(pixels)

# Get representative RGB colors
colors = kmeans.cluster_centers_.astype(np.uint8)

# Get cluster assignment for each pixel
labels = kmeans.labels_

# Replace each pixel with its cluster's representative color
clustered_pixels = colors[labels]

# Reshape back into original image dimensions
clustered_arr = clustered_pixels.reshape(arr.shape)

# Display and save clustered image
clustered_image = Image.fromarray(clustered_arr)
clustered_image.show()
clustered_image.save("clustered.png")

# Get the RGB values of the cluster centers
colors = kmeans.cluster_centers_.astype(np.uint8)

# Replace each pixel with its assigned cluster color
clustered_pixels = colors[kmeans.labels_]

# Reshape back to the original image dimensions
clustered_arr = clustered_pixels.reshape(arr.shape)

# Convert NumPy array back to an image
clustered_image = Image.fromarray(clustered_arr)

# Display the image
clustered_image.show()

clustered_image.save("clustered.png")