#pragma once

int header_proto(int a);

class IService {
public:
    virtual ~IService() = default;
    virtual void pure_op() = 0;
};
