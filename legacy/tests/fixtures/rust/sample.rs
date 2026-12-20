pub mod inner {
    /// Inside inline module.
    pub fn inside_mod() {
        helper(1);
    }
}

pub trait Processor {
    fn required_op(&self);

    fn default_op(&self, items: &[i32]) -> i32 {
        let mut total = 0;
        for item in items {
            total += item;
            helper(*item);
        }
        total
    }
}

pub fn loop_fn(n: i32) -> i32 {
    let mut acc = 0;
    for i in 0..n {
        acc += i;
    }
    acc
}

fn helper(_x: i32) {}
