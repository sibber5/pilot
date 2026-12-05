package golden

// Box is a generic container.
type Box[T any] struct {
	Items []T
}

// Get returns the slice of items.
func (b *Box[T]) Get() []T {
	return b.Items
}

// Filter filters string items by predicate.
func Filter(items []string, keep bool) []int {
	var out []int
	for i := range items {
		if keep && i >= 0 {
			out = append(out, i)
		}
	}
	return out
}
