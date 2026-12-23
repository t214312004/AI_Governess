type Point = readonly number[];

// Compact radial basis. Controls outside the radius cannot pull on distant joints.
function influence(a: Point, b: Point, radius: number) {
  const r = Math.hypot(a[0] - b[0], a[1] - b[1]) / radius;
  return r < 1 ? (1 - r) ** 4 * (1 + 4 * r) : 0;
}

export function fitOutline(points: Point[], displacements: Point[], radius: number) {
  // Fit both offsets to the same landmark matrix. A small regularizer keeps
  // neighbouring ink/contour marks from pulling the surrounding mesh apart.
  const count = points.length;
  const matrix = points.map((point, row) => [
    ...points.map((control, column) => influence(point, control, radius) + (row === column ? .045 : 0)),
    ...displacements[row],
  ]);
  for (let i = 0; i < count; i++) {
    const diagonal = matrix[i][i];
    for (let j = i; j < count + 2; j++) matrix[i][j] /= diagonal;
    for (let row = 0; row < count; row++) {
      if (row === i) continue;
      const factor = matrix[row][i];
      for (let j = i; j < count + 2; j++) matrix[row][j] -= factor * matrix[i][j];
    }
  }
  return (point: Point) => {
    let x = 0, y = 0;
    for (let i = 0; i < count; i++) {
      const weight = influence(point, points[i], radius);
      x += weight * matrix[i][count];
      y += weight * matrix[i][count + 1];
    }
    return [x, y];
  };
}
